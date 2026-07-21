"""
分镜脚本生成流水线 — 端到端从 report.json 到 storyboard.json。

流水线阶段：
    report.json
        │
        ▼
    [1] structure_parser.extract_viral_highlights()
        │  ViralReport
        ▼
    [2] text_rewrite.rewrite_viral_report()
        │  RewriteOutput
        ▼
    [3] storyboard.build_storyboard()
        │  Storyboard
        ▼
    [4] asset_query.search_and_backfill()
        │  Storyboard (with assets)
        ▼
    storyboard.json + storyboard.html

职责：
    1. 协调 4 个阶段的顺序执行
    2. 提供 PipelineContext 追踪阶段状态
    3. 支持 CLI 入口（python -m src.rewriter.script_gen）
    4. 支持编程式 API（generate_storyboard / generate_storyboard_from_report）

输入：report.json 路径（或 report dict）
输出：Storyboard + 导出文件路径
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from .models_v2 import (
    AssetMatch,
    AssetQuery,
    PipelineContext,
    RewriteConfig,
    RewriteOutput,
    RewriteRequest,
    RewriteResult,
    ScriptSegment,
    ShotSpec,
    Storyboard,
    ViralHighlight,
    ViralReport,
)

from .structure_parser import (
    StructureParser,
    extract_explosive_points as extract_viral_highlights,
)
from .text_rewrite import TextRewriter, rewrite_report as rewrite_viral_report
from .storyboard import (
    StoryboardBuilder,
    build_storyboard_scenes as build_storyboard,
)
from .asset_query import AssetQueryGenerator, search_and_backfill

# Phase2 adapter: bridge V1→V2 for structure_parser and text_rewrite
from .model_adapter import (
    StoryboardRenderer,
    explosive_to_viral,
    rewrite_segment_to_script,
    rewrite_result_to_output,
    storyboard_scene_to_shot,
)


# ═══════════════════════════════════════════════════════════════════════════
# ScriptGenerationPipeline — 流水线编排器
# ═══════════════════════════════════════════════════════════════════════════

class ScriptGenerationPipeline:
    """端到端分镜脚本生成流水线。

    每个阶段有独立的入口方法，也可以调用 run() 一键执行全流程。

    Usage:
        pipeline = ScriptGenerationPipeline(config=RewriteConfig(nick="科技数码"))
        result = pipeline.run("outputs/reports/vid001_report.json")
        # 或分步执行：
        viral = pipeline.stage1_extract(report_dict)
        rewritten = pipeline.stage2_rewrite(viral, original_text="...")
        storyboard = pipeline.stage3_storyboard(viral, rewritten)
        storyboard = pipeline.stage4_assets(storyboard)
    """

    def __init__(
        self,
        config: Optional[RewriteConfig] = None,
        llm_client: Optional[Any] = None,
    ) -> None:
        """初始化流水线。

        Args:
            config: 全局配置.
            llm_client: LLM 客户端。为 None 时自动获取.
        """
        self.config = config or RewriteConfig()
        self.llm_client = llm_client
        self.ctx = PipelineContext(config=self.config)

        # 延迟初始化各阶段组件
        self._parser: Optional[StructureParser] = None
        self._rewriter: Optional[TextRewriter] = None
        self._storyboard_builder: Optional[StoryboardBuilder] = None
        self._asset_generator: Optional[AssetQueryGenerator] = None

    # ── 组件懒加载 ────────────────────────────────────────────────

    @property
    def parser(self) -> StructureParser:
        """获取或创建 StructureParser 实例."""
        if self._parser is None:
            self._parser = StructureParser()
        return self._parser

    @property
    def rewriter(self) -> TextRewriter:
        """获取或创建 TextRewriter 实例."""
        if self._rewriter is None:
            self._rewriter = TextRewriter(config=self.config)
        return self._rewriter

    @property
    def storyboard_builder(self) -> StoryboardBuilder:
        """获取或创建 StoryboardBuilder 实例."""
        if self._storyboard_builder is None:
            self._storyboard_builder = StoryboardBuilder()
        return self._storyboard_builder

    @property
    def asset_generator(self) -> AssetQueryGenerator:
        """获取或创建 AssetQueryGenerator 实例."""
        if self._asset_generator is None:
            self._asset_generator = AssetQueryGenerator(top_k=3)
        return self._asset_generator

    # ── 全流程入口 ────────────────────────────────────────────────

    def run(
        self,
        report_source: dict[str, Any] | str | Path,
        original_text: str = "",
        output_dir: Optional[str] = None,
        output_name: Optional[str] = None,
    ) -> PipelineContext:
        """执行完整流水线：report → storyboard。

        自动加载 LLM client（如未提供）并协调 4 个阶段。

        Args:
            report_source: 分析报告 dict 或 JSON 文件路径.
            original_text: 原视频文案（用于降级方案）.
            output_dir: 输出目录（默认使用 config.output_dir）.
            output_name: 输出文件名（默认从 report 文件名推断）.

        Returns:
            PipelineContext: 包含所有阶段产出和错误列表.

        Raises:
            FileNotFoundError: 文件路径不存在.
            RuntimeError: 关键阶段失败且无降级方案.
        """
        logger.info("=" * 55)
        logger.info("分镜脚本生成流水线启动")
        logger.info(f"  领域: {self.config.nick} | 风格: {self.config.style}")
        logger.info(f"  LLM: {'启用' if self.config.use_llm else '禁用'} | "
                    f"素材搜索: {'启用' if self.config.use_asset_search else '禁用'}")
        logger.info("=" * 55)

        # ── 阶段 0: 加载报告 ──────────────────────────────────
        if isinstance(report_source, (str, Path)):
            report_path = Path(report_source)
            if not report_path.exists():
                raise FileNotFoundError(f"报告文件不存在: {report_path}")
            with open(report_path, encoding="utf-8") as f:
                report = json.load(f)
            if output_name is None:
                output_name = report_path.stem.replace("_report", "") + "_storyboard"
        else:
            report = report_source
            output_name = output_name or "storyboard"

        if output_dir is None:
            output_dir = self.config.output_dir

        # 自动获取 original_text
        if not original_text:
            original_text = report.get("script", {}).get("full_text", "")

        # 自动获取 LLM client
        if self.llm_client is None and self.config.use_llm:
            try:
                from .llm_client import get_llm_client
                self.llm_client = get_llm_client()
            except Exception as exc:
                logger.warning(f"无法获取 LLM 客户端: {exc}")
                self.config.use_llm = False

        # ── 阶段 1: 爆点提取 ──────────────────────────────────
        viral_report = self.stage1_extract(report)
        self.ctx.viral_report = viral_report

        # ── 阶段 2: 文案改写 ──────────────────────────────────
        rewrite_output = self.stage2_rewrite(viral_report, original_text)
        self.ctx.rewrite_output = rewrite_output

        # ── 阶段 3: 分镜组装 ──────────────────────────────────
        storyboard = self.stage3_storyboard(viral_report, rewrite_output)
        self.ctx.storyboard = storyboard

        # ── 阶段 4: 素材搜索 ──────────────────────────────────
        if self.config.use_asset_search:
            storyboard = self.stage4_assets(storyboard)
            self.ctx.storyboard = storyboard

        # ── 导出 ──────────────────────────────────────────────
        self._export(storyboard, output_dir, output_name)

        # ── 总结 ──────────────────────────────────────────────
        self._print_summary(storyboard, output_dir, output_name)

        return self.ctx

    # ── 各阶段独立方法 ────────────────────────────────────────────

    def stage1_extract(self, report: dict[str, Any]) -> ViralReport:
        """阶段 1: 从 report dict 中提取爆款基因。

        调用 StructureParser.parse() 遍历所有维度提取 ViralHighlight。

        Args:
            report: 分析报告字典.

        Returns:
            ViralReport: 爆款基因摘要.
        """
        logger.info("[1/4] 爆点提取...")
        try:
            viral_report = self.parser.parse(report)
            logger.info(
                f"  提取 {len(viral_report.highlights)} 条爆点, "
                f"爆款评分: {viral_report.overall_viral_score:.0f}/100"
            )
            return viral_report
        except Exception as exc:
            self.ctx.add_error("stage1_extract", str(exc))
            raise

    def stage2_rewrite(
        self,
        viral_report: ViralReport,
        original_text: str = "",
    ) -> RewriteOutput:
        """阶段 2: 基于爆款基因改写文案。

        调用 TextRewriter.rewrite() → LLM 或降级方案。

        Args:
            viral_report: 爆款基因摘要.
            original_text: 原视频文案（用于降级方案）.

        Returns:
            RewriteOutput: 改写后的文案 + 分段.
        """
        logger.info("[2/4] 文案改写...")
        try:
            output = self.rewriter.rewrite(
                viral_report=viral_report,
                llm_client=self.llm_client if self.config.use_llm else None,
                original_text=original_text,
            )
            logger.info(
                f"  改写完成: {output.total_chars} 字, "
                f"{len(output.segments)} 段, "
                f"方法: {output.rewrite_method}"
            )
            if output.title:
                logger.info(f"  标题: {output.title}")
            if output.hook:
                logger.info(f"  钩子: {output.hook}")
            return output
        except Exception as exc:
            self.ctx.add_error("stage2_rewrite", str(exc))
            raise

    def stage3_storyboard(
        self,
        viral_report: ViralReport,
        rewrite_output: RewriteOutput,
    ) -> Storyboard:
        """阶段 3: 将改写文案映射为分镜表。

        调用 StoryboardBuilder.build() → 为每个 ScriptSegment 分配 ShotSpec。

        Args:
            viral_report: 爆款基因摘要.
            rewrite_output: 改写后的文案.

        Returns:
            Storyboard: 完整分镜表.
        """
        logger.info("[3/4] 分镜组装...")
        try:
            storyboard = self.storyboard_builder.build(viral_report, rewrite_output)
            logger.info(
                f"  分镜完成: {storyboard.shot_count} 镜, "
                f"总时长 {storyboard.duration_total_sec:.1f}s, "
                f"平均 {storyboard.duration_total_sec / storyboard.shot_count:.1f}s/镜"
            )
            return storyboard
        except Exception as exc:
            self.ctx.add_error("stage3_storyboard", str(exc))
            raise

    def stage4_assets(self, storyboard: Storyboard) -> Storyboard:
        """阶段 4: 为分镜表搜索/匹配素材。

        调用 AssetQueryGenerator → 生成关键词 → 搜索素材库 → 回填 asset_path。

        Args:
            storyboard: 分镜表.

        Returns:
            回填素材路径后的分镜表（原地修改）.
        """
        logger.info("[4/4] 素材搜索...")
        try:
            queries = self.asset_generator.generate_for_storyboard(storyboard)
            self.ctx.asset_queries = queries

            matches = self.asset_generator.search_all(queries)
            self.ctx.asset_matches = [m for sublist in matches for m in sublist]

            self.asset_generator.backfill_assets(storyboard.shots, matches)

            hit_count = sum(1 for s in storyboard.shots if s.asset_path)
            logger.info(f"  素材命中: {hit_count}/{storyboard.shot_count} 镜")
        except Exception as exc:
            self.ctx.add_error("stage4_assets", str(exc))
            logger.warning(f"素材搜索失败（非致命）: {exc}")

        return storyboard

    # ── 导出 ──────────────────────────────────────────────────────

    def _export(
        self,
        storyboard: Storyboard,
        output_dir: str,
        output_name: str,
    ) -> dict[str, str]:
        """导出分镜表为 HTML + JSON。

        Args:
            storyboard: 分镜表.
            output_dir: 输出目录.
            output_name: 输出文件名.

        Returns:
            {"html": str, "json": str}.
        """
        renderer = StoryboardRenderer(output_dir=output_dir)
        files = renderer.save_all(storyboard, output_name)
        self.ctx.storyboard = storyboard
        return files

    def _print_summary(
        self,
        storyboard: Storyboard,
        output_dir: str,
        output_name: str,
    ) -> None:
        """打印流水线执行总结。

        Args:
            storyboard: 分镜表.
            output_dir: 输出目录.
            output_name: 输出文件名.
        """
        logger.info("=" * 55)
        logger.info("流水线执行完成！")
        logger.info(f"  标题: {storyboard.title}")
        logger.info(f"  镜头数: {storyboard.shot_count}")
        logger.info(f"  总时长: {storyboard.duration_total_sec:.1f}s")
        logger.info(f"  全局风格: {storyboard.global_style}")
        logger.info(f"  素材命中: {sum(1 for s in storyboard.shots if s.asset_path)}/"
                    f"{storyboard.shot_count}")
        logger.info(f"  JSON: {output_dir}/{output_name}.json")
        logger.info(f"  HTML: {output_dir}/{output_name}.html")
        if self.ctx.errors:
            logger.warning(f"  非致命错误: {len(self.ctx.errors)} 条")
        logger.info("=" * 55)


# ═══════════════════════════════════════════════════════════════════════════
# 编程式 API
# ═══════════════════════════════════════════════════════════════════════════

def generate_storyboard(
    analysis_path: str | Path,
    output_dir: Optional[str] = None,
    nick: str = "科技数码",
    style: str = "口语化",
    use_llm: bool = True,
    use_asset_search: bool = True,
) -> dict[str, Any]:
    """从 report.json 文件路径生成 storyboard.json。

    这是面向 CLI 和外部调用的主入口函数。

    Args:
        analysis_path: analyzer 报告 JSON 文件路径.
        output_dir: 输出目录.
        nick: 内容领域.
        style: 文案风格.
        use_llm: 是否启用 LLM 改写.
        use_asset_search: 是否启用素材搜索.

    Returns:
        {
            "storyboard": dict (5.3 格式),
            "rewritten": dict (RewriteOutput),
            "viral_report": dict (ViralReport),
            "report_files": {"json": str, "html": str},
        }

    Raises:
        FileNotFoundError: 报告文件不存在.
    """
    config = RewriteConfig(
        nick=nick,
        style=style,
        use_llm=use_llm,
        use_asset_search=use_asset_search,
        output_dir=output_dir or "outputs/storyboards",
    )

    pipeline = ScriptGenerationPipeline(config=config)
    ctx = pipeline.run(report_source=analysis_path)

    storyboard = ctx.storyboard
    if storyboard is None:
        raise RuntimeError("流水线执行失败：storyboard 为 None")

    return {
        "storyboard": storyboard.to_dict(),
        "rewritten": {
            "full_text": ctx.rewrite_output.full_text if ctx.rewrite_output else "",
            "segments": [
                {
                    "text": s.text, "duration_sec": s.duration_sec,
                    "type": s.segment_type, "keywords": s.keywords,
                }
                for s in (ctx.rewrite_output.segments if ctx.rewrite_output else [])
            ],
            "original_structure": (
                ctx.rewrite_output.original_structure_profile
                if ctx.rewrite_output else {}
            ),
            "speech_rate": (
                ctx.rewrite_output.speech_rate_chars_per_sec
                if ctx.rewrite_output else 5.0
            ),
        },
        "viral_report": ctx.viral_report.to_dict() if ctx.viral_report else {},
        "errors": ctx.errors,
    }


def generate_storyboard_from_report_dict(
    report: dict[str, Any],
    nick: str = "科技数码",
    style: str = "口语化",
    use_asset_search: bool = True,
) -> Storyboard:
    """从内存中的 report dict 生成 Storyboard（编程式 API）。

    调用 LLM 进行文案改写（不改写则直接抛异常，不降级）。

    Args:
        report: 分析报告字典.
        nick: 内容领域.
        style: 文案风格.
        use_asset_search: 是否搜索素材.

    Returns:
        Storyboard 对象.

    Raises:
        RuntimeError: LLM 不可用或调用失败.
    """
    config = RewriteConfig(
        nick=nick,
        style=style,
        use_llm=True,  # 强制 LLM
        use_asset_search=use_asset_search,
    )

    pipeline = ScriptGenerationPipeline(config=config)

    # 阶段 1
    viral_report = pipeline.stage1_extract(report)

    # 阶段 2 (强制 LLM)
    original_text = report.get("script", {}).get("full_text", "")
    rewrite_output = pipeline.stage2_rewrite(viral_report, original_text)

    # 阶段 3
    storyboard = pipeline.stage3_storyboard(viral_report, rewrite_output)

    # 阶段 4
    if use_asset_search:
        storyboard = pipeline.stage4_assets(storyboard)

    # 如果有 LLM 生成的 title，覆盖到 storyboard
    if rewrite_output.title:
        storyboard.title = rewrite_output.title

    return storyboard


# ═══════════════════════════════════════════════════════════════════════════
# CLI 入口
# ═══════════════════════════════════════════════════════════════════════════

def _build_cli_parser() -> argparse.ArgumentParser:
    """构建 CLI 参数解析器。

    Returns:
        ArgumentParser 实例.
    """
    parser = argparse.ArgumentParser(
        description="分镜脚本生成器 — 基于拆解报告生成新视频分镜表",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m src.rewriter.script_gen -a outputs/reports/vid001_report.json
  python -m src.rewriter.script_gen -a report.json -o outputs/my_storyboards/
  python -m src.rewriter.script_gen -a report.json --no-llm --no-asset-search
  python -m src.rewriter.script_gen -a report.json --nick 美食 --style 幽默
        """,
    )
    parser.add_argument(
        "--analysis", "-a", required=True,
        help="拆解报告 JSON 文件路径",
    )
    parser.add_argument(
        "--output", "-o", default=None,
        help="分镜表输出目录（默认：outputs/storyboards）",
    )
    parser.add_argument(
        "--nick", default="科技数码",
        help="内容领域（默认：科技数码）",
    )
    parser.add_argument(
        "--style", default="口语化",
        help="文案风格（默认：口语化）",
    )
    parser.add_argument(
        "--no-llm", action="store_true",
        help="禁用 LLM，使用同义词替换模式",
    )
    parser.add_argument(
        "--no-asset-search", action="store_true",
        help="禁用素材库搜索",
    )
    return parser


if __name__ == "__main__":
    # 配置 loguru 输出
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    args = _build_cli_parser().parse_args()

    try:
        result = generate_storyboard(
            analysis_path=args.analysis,
            output_dir=args.output,
            nick=args.nick,
            style=args.style,
            use_llm=not args.no_llm,
            use_asset_search=not args.no_asset_search,
        )

        # 输出 JSON 摘要到 stdout
        summary = {
            "title": result["storyboard"]["title"],
            "shots": result["storyboard"]["shot_count"],
            "duration_total_sec": result["storyboard"]["duration_total_sec"],
            "rewrite_method": "LLM" if not args.no_llm else "synonym_fallback",
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))

    except FileNotFoundError as e:
        logger.error(str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        logger.warning("用户中断")
        sys.exit(130)
    except Exception as e:
        logger.exception(f"流水线执行失败: {e}")
        sys.exit(1)
