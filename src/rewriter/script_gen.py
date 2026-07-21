"""
分镜脚本生成流水线 — 端到端从 report.json 到 storyboard.json (V2).

流水线阶段:
    report.json
        │
        ▼  [1] StructureParser → list[ExplosivePoint]
        │       + explosive_list_to_viral_report()
        │  ViralReport
        ▼  [2] TextRewriter.rewrite()
        │  RewriteOutput
        ▼  [3] StoryboardBuilder.build(segments)
        │  Storyboard
        ▼  [4] AssetQueryGenerator + search_and_backfill()
        │  Storyboard (with assets)
        ▼
    storyboard.json + storyboard.html

Usage:
    python -m src.rewriter.script_gen -a outputs/reports/vid001_report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from .data_models import (
    AssetMatch,
    AssetQuery,
    PipelineContext,
    RewriteConfig,
    RewriteOutput,
    ScriptSegment,
    ShotSpec,
    Storyboard,
    ViralHighlight,
    ViralReport,
)

from .structure_parser import StructureParser
from .text_rewrite import TextRewriter
from .storyboard import StoryboardBuilder, StoryboardRenderer
from .asset_query import AssetQueryGenerator, search_and_backfill


# ═══════════════════════════════════════════════════════════════════════════
# Helper: robust report JSON loading with encoding fallback
# ═══════════════════════════════════════════════════════════════════════════

def _load_report_json(report_path: Path) -> dict[str, Any]:
    """Load a report JSON file with encoding auto-detection."""
    encodings: list[str] = ["utf-8", "utf-16", "utf-16-le", "utf-16-be", "latin-1"]
    last_error: Optional[Exception] = None
    for enc in encodings:
        try:
            raw = report_path.read_text(encoding=enc)
            report = json.loads(raw)
            if enc != "utf-8":
                logger.info(f"报告文件编码: {enc} (非 UTF-8，已自动检测)")
            return report
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            last_error = exc
            continue
    raise json.JSONDecodeError(f"无法解码报告文件 {report_path}: {last_error}", doc="", pos=0)


# ═══════════════════════════════════════════════════════════════════════════
# ScriptGenerationPipeline
# ═══════════════════════════════════════════════════════════════════════════

class ScriptGenerationPipeline:
    """端到端分镜脚本生成流水线 (V2)."""

    def __init__(
        self,
        config: Optional[RewriteConfig] = None,
        llm_client: Optional[Any] = None,
    ) -> None:
        self.config = config or RewriteConfig()
        self.llm_client = llm_client
        self.ctx = PipelineContext(config=self.config)

        self._parser: Optional[StructureParser] = None
        self._rewriter: Optional[TextRewriter] = None
        self._storyboard_builder: Optional[StoryboardBuilder] = None
        self._asset_generator: Optional[AssetQueryGenerator] = None

    # ── Lazy init ────────────────────────────────────────────────

    @property
    def parser(self) -> StructureParser:
        if self._parser is None:
            self._parser = StructureParser()
        return self._parser

    @property
    def rewriter(self) -> TextRewriter:
        if self._rewriter is None:
            self._rewriter = TextRewriter()
        return self._rewriter

    @property
    def storyboard_builder(self) -> StoryboardBuilder:
        if self._storyboard_builder is None:
            self._storyboard_builder = StoryboardBuilder()
        return self._storyboard_builder

    @property
    def asset_generator(self) -> AssetQueryGenerator:
        if self._asset_generator is None:
            self._asset_generator = AssetQueryGenerator(top_k=3)
        return self._asset_generator

    # ── Main entry ───────────────────────────────────────────────

    def run(
        self,
        report_source: dict[str, Any] | str | Path,
        original_text: str = "",
        output_dir: Optional[str] = None,
        output_name: Optional[str] = None,
        asset_domain: str = "",
        rewrite_mode: str = "rule",
        prefer_tag: str = "",
        exclude_tag: str = "",
        hard_subtitle_policy: str = "keep",
    ) -> PipelineContext:
        """Execute full pipeline: report → storyboard.

        Args:
            report_source: Analysis report dict or JSON file path.
            original_text: Original voiceover text (fallback).
            output_dir: Output directory.
            output_name: Output filename base.

        Returns:
            PipelineContext with all stage outputs.
        """
        logger.info("=" * 55)
        logger.info("分镜脚本生成流水线启动 (V2)")
        logger.info(f"  领域: {self.config.nick} | 风格: {self.config.style}")
        logger.info(f"  LLM: {'启用' if self.config.use_llm else '禁用'} | "
                    f"素材搜索: {'启用' if self.config.use_asset_search else '禁用'}")
        logger.info("=" * 55)

        # ── Stage 0: Load report ──
        if isinstance(report_source, (str, Path)):
            report_path = Path(report_source)
            if not report_path.exists():
                raise FileNotFoundError(f"报告文件不存在: {report_path}")
            report = _load_report_json(report_path)
            if output_name is None:
                output_name = report_path.stem.replace("_report", "") + "_storyboard"
        else:
            report = report_source
            output_name = output_name or "storyboard"

        if output_dir is None:
            output_dir = self.config.output_dir

        if not original_text:
            original_text = report.get("script", {}).get("full_text", "")

        if self.llm_client is None and self.config.use_llm:
            try:
                from .llm_client import get_llm_client
                self.llm_client = get_llm_client()
            except Exception as exc:
                logger.warning(f"无法获取 LLM 客户端: {exc}")
                self.config.use_llm = False

        # ── Stage 1: Extract hotspots ──
        viral_report = self.stage1_extract(report)
        self.ctx.viral_report = viral_report

        # ── Stage 2: Rewrite script ──
        rewrite_output = self.stage2_rewrite(viral_report, original_text, rewrite_mode=rewrite_mode)
        self.ctx.rewrite_output = rewrite_output

        # ── Stage 3: Build storyboard ──
        storyboard = self.stage3_storyboard(viral_report, rewrite_output)
        self.ctx.storyboard = storyboard

        # ── Stage 4: Asset search ──
        if self.config.use_asset_search:
            storyboard = self.stage4_assets(storyboard, asset_domain=asset_domain, prefer_tag=prefer_tag, exclude_tag=exclude_tag, hard_subtitle_policy=hard_subtitle_policy)
            self.ctx.storyboard = storyboard

        # ── Export ──
        self._export(storyboard, output_dir, output_name)
        self._print_summary(storyboard, output_dir, output_name)

        return self.ctx

    # ── Stage methods ────────────────────────────────────────────

    def stage1_extract(self, report: dict[str, Any]) -> ViralReport:
        """Stage 1: Extract viral highlights from report dict.

        StructureParser.parse() now returns ViralReport directly.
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
        rewrite_mode: str = "rule",
    ) -> RewriteOutput:
        """Stage 2: Rewrite script from viral report. Phase 1.4: supports rewrite_mode."""
        mode_label = {"rule":"rule_engine","llm":"llm","original":"original","hybrid":"hybrid"}
        logger.info(f"[2/4] 文案改写 (mode={rewrite_mode})...")
        # Phase 1.4: set nick on rewriter for template selection
        self.rewriter._nick = self.config.nick
        try:
            if rewrite_mode == "llm":
                output = self.rewriter.rewrite_with_llm(
                    viral_report=viral_report,
                    original_text=original_text,
                    llm_client=self.llm_client if self.config.use_llm else None,
                )
            elif rewrite_mode == "original":
                output = self.rewriter.rewrite_original(
                    viral_report=viral_report,
                    original_text=original_text,
                )
            elif rewrite_mode == "hybrid":
                # hybrid: use rule engine with llm for title/hook enhancement
                output = self.rewriter.rewrite(
                    viral_report=viral_report,
                    original_text=original_text,
                    llm_client=self.llm_client if self.config.use_llm else None,
                )
                if self.llm_client and self.config.use_llm:
                    try:
                        from .llm_client import generate
                        new_title = generate(f"Rewrite this title to be more engaging (max 20 chars): {output.title}")
                        if new_title:
                            output.title = new_title[:20]
                        output.rewrite_method = "hybrid"
                    except Exception:
                        pass
            else:
                output = self.rewriter.rewrite(
                    viral_report=viral_report,
                    original_text=original_text,
                    llm_client=self.llm_client if self.config.use_llm else None,
                )
            logger.info(
                f"  改写完成: {output.total_chars} 字, "
                f"{len(output.segments)} 段, "
                f"Rewrite method: {output.rewrite_method}"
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
        """Stage 3: Build storyboard from segments.

        Calls StoryboardBuilder.build(segments) → Storyboard.
        """
        logger.info("[3/4] 分镜组装...")
        try:
            storyboard = self.storyboard_builder.build(rewrite_output.segments)
            logger.info(
                f"  分镜完成: {storyboard.shot_count} 镜, "
                f"总时长 {storyboard.duration_total_sec:.1f}s, "
                f"平均 {storyboard.duration_total_sec / max(storyboard.shot_count, 1):.1f}s/镜"
            )
            return storyboard
        except Exception as exc:
            self.ctx.add_error("stage3_storyboard", str(exc))
            raise

    def stage4_assets(self, storyboard: Storyboard, asset_domain: str = "", prefer_tag: str = "", exclude_tag: str = "", hard_subtitle_policy: str = "keep") -> Storyboard:
        """Stage 4: Search assets and backfill paths."""
        logger.info("[4/4] 素材搜索...")
        if asset_domain:
            logger.info(f"  asset_domain: {asset_domain}")
        try:
            queries = self.asset_generator.generate_for_storyboard(storyboard)
            self.ctx.asset_queries = queries
            matches = self.asset_generator.search_all(
                queries, asset_domain=asset_domain, prefer_tag=prefer_tag,
                exclude_tag=exclude_tag, shots=storyboard.shots,
                hard_subtitle_policy=hard_subtitle_policy,
            )
            self.ctx.asset_matches = [m for sl in matches for m in sl]
            self.asset_generator.backfill_assets(storyboard.shots, matches)
            # Phase 1.2: carry BGM from generator to storyboard
            if hasattr(self.asset_generator, "_global_bgm") and self.asset_generator._global_bgm:
                storyboard.global_bgm = self.asset_generator._global_bgm
            if asset_domain:
                storyboard._asset_domain = asset_domain
            hit = sum(1 for s in storyboard.shots if s.asset_path)
            logger.info(f"  素材命中: {hit}/{storyboard.shot_count} 镜")
        except Exception as exc:
            self.ctx.add_error("stage4_assets", str(exc))
            logger.warning(f"素材搜索失败（非致命）: {exc}")
        return storyboard

    # ── Export ───────────────────────────────────────────────────

    def _export(
        self, storyboard: Storyboard, output_dir: str, output_name: str
    ) -> dict[str, str]:
        renderer = StoryboardRenderer(output_dir=output_dir)
        return renderer.save_all(storyboard, output_name)

    def _print_summary(
        self, storyboard: Storyboard, output_dir: str, output_name: str
    ) -> None:
        logger.info("=" * 55)
        logger.info("流水线执行完成！")
        logger.info(f"  标题: {storyboard.title}")
        logger.info(f"  镜头数: {storyboard.shot_count}")
        logger.info(f"  总时长: {storyboard.duration_total_sec:.1f}s")
        logger.info(f"  全局风格: {storyboard.global_style}")
        hit = sum(1 for s in storyboard.shots if s.asset_path)
        logger.info(f"  素材命中: {hit}/{storyboard.shot_count}")
        logger.info(f"  JSON: {output_dir}/{output_name}.json")
        logger.info(f"  HTML: {output_dir}/{output_name}.html")
        if self.ctx.errors:
            logger.warning(f"  非致命错误: {len(self.ctx.errors)} 条")
        logger.info("=" * 55)


# ═══════════════════════════════════════════════════════════════════════════
# Programmatic API
# ═══════════════════════════════════════════════════════════════════════════

def generate_storyboard(
    analysis_path: str | Path,
    output_dir: Optional[str] = None,
    nick: str = "科技数码",
    style: str = "口语化",
    use_llm: bool = True,
    use_asset_search: bool = True,
) -> dict[str, Any]:
    """From report.json path → storyboard.json."""
    config = RewriteConfig(
        nick=nick, style=style, use_llm=use_llm,
        use_asset_search=use_asset_search,
        output_dir=output_dir or "outputs/storyboards",
    )
    pipeline = ScriptGenerationPipeline(config=config)
    ctx = pipeline.run(report_source=analysis_path)
    sb = ctx.storyboard
    if sb is None:
        raise RuntimeError("流水线执行失败：storyboard 为 None")
    return {
        "title": sb.title,
        "shots": sb.shot_count,
        "duration_total_sec": sb.duration_total_sec,
        "storyboard": [
            {
                "shot_id": s.shot_id, "duration_sec": s.duration_sec,
                "shot_type": s.shot_type, "camera_motion": s.camera_motion,
                "scene_description": s.scene_description,
                "emotion_target": s.emotion_target,
                "keywords": s.keywords_for_asset_search,
                "asset_path": s.asset_path,
            }
            for s in sb.shots
        ],
        "errors": ctx.errors,
    }


def generate_storyboard_from_report_dict(
    report: dict[str, Any],
    nick: str = "科技数码",
    style: str = "口语化",
    use_asset_search: bool = True,
    asset_domain: str = "",
    rewrite_mode: str = "rule",
    prefer_tag: str = "",
    exclude_tag: str = "",
    hard_subtitle_policy: str = "keep",
) -> Storyboard:
    """From in-memory report dict → Storyboard object."""
    config = RewriteConfig(
        nick=nick, style=style, use_llm=True,
        use_asset_search=use_asset_search,
    )
    if not asset_domain:
        n = nick.lower()
        if "短剧" in n or "short" in n or "drama" in n: asset_domain = "short_drama"
        elif "健身" in n or "训练" in n or "fitness" in n: asset_domain = "fitness"
        elif "风景" in n or "旅游" in n or "scenery" in n: asset_domain = "scenery"
    # Phase 1.8: mode-based default tags
    if not prefer_tag and not exclude_tag:
        if "短剧" in nick.lower() or "short" in nick.lower():
            prefer_tag = "dialogue,conflict,reaction,stage"
            exclude_tag = "fitness,scenery,test,watermark,low_quality"
        elif "健身" in nick.lower() or "fitness" in nick.lower():
            prefer_tag = "fitness,close_up,product"
            exclude_tag = "scenery,test"
        elif "营销" in nick.lower() or "marketing" in nick.lower():
            prefer_tag = "close_up,product,broll,reaction"
            exclude_tag = "fitness,scenery,test"
    pipeline = ScriptGenerationPipeline(config=config)
    ctx = pipeline.run(report_source=report, asset_domain=asset_domain, rewrite_mode=rewrite_mode, prefer_tag=prefer_tag, exclude_tag=exclude_tag, hard_subtitle_policy=hard_subtitle_policy)
    if ctx.storyboard is None:
        raise RuntimeError("流水线执行失败：storyboard 为 None")
    return ctx.storyboard


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    parser = argparse.ArgumentParser(description="分镜脚本生成器")
    parser.add_argument("--analysis", "-a", required=True, help="拆解报告 JSON 文件路径")
    parser.add_argument("--output", "-o", default=None, help="输出目录")
    parser.add_argument("--nick", default="科技数码", help="内容领域")
    parser.add_argument("--style", default="口语化", help="文案风格")
    parser.add_argument("--no-llm", action="store_true", help="禁用 LLM")
    parser.add_argument("--no-asset-search", action="store_true", help="禁用素材搜索")
    args = parser.parse_args()

    try:
        result = generate_storyboard(
            analysis_path=args.analysis, output_dir=args.output,
            nick=args.nick, style=args.style,
            use_llm=not args.no_llm, use_asset_search=not args.no_asset_search,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except FileNotFoundError as e:
        logger.error(str(e)); sys.exit(1)
    except KeyboardInterrupt:
        logger.warning("用户中断"); sys.exit(130)
    except Exception as e:
        logger.exception(f"流水线执行失败: {e}"); sys.exit(1)
