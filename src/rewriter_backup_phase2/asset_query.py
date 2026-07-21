"""
素材搜索关键词生成器 — 从 ShotSpec 自动生成素材检索查询。

职责：
    1. 根据 ShotSpec 的视觉属性自动生成搜索关键词
    2. 根据 scene_description 语义扩展关键词（中英双语）
    3. 调用素材库搜索接口（可选）
    4. 将匹配结果回填到 ShotSpec.asset_path

输入：Storyboard.shots (list[ShotSpec])
输出：list[AssetQuery] + 回填 asset_path 后的 ShotSpec 列表

整体流水线位置：
    Storyboard → [AssetQueryGenerator] → AssetQuery → searcher.search() → AssetMatch
                     ↓
              ShotSpec.asset_path ← 回填
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from .models_v2 import AssetMatch, AssetQuery, ShotSpec, Storyboard


# ═══════════════════════════════════════════════════════════════════════════
# 关键词生成规则
# ═══════════════════════════════════════════════════════════════════════════

# 景别 → 英文搜索词映射
SHOT_TYPE_KEYWORDS: dict[str, list[str]] = {
    "close_up": ["close up", "macro", "detail shot", "bokeh background"],
    "medium": ["medium shot", "waist shot", "portrait framing"],
    "wide": ["wide shot", "establishing shot", "landscape", "full body"],
    "product_show": ["product showcase", "commercial", "slow motion product", "studio lighting"],
    "text_overlay": ["clean background", "gradient background", "solid color bg"],
}

# 色调 → 关键词映射
COLOR_TEMP_KEYWORDS: dict[str, list[str]] = {
    "warm": ["warm lighting", "golden hour", "sunset tones", "cozy atmosphere"],
    "cool": ["cool tones", "blue hour", "cyberpunk", "clinical clean"],
    "neutral": ["natural light", "daylight", "balanced"],
}

# 运镜 → 关键词映射
CAMERA_MOTION_KEYWORDS: dict[str, list[str]] = {
    "static": ["static shot", "tripod", "steady"],
    "pan_right": ["camera pan", "sweeping shot", "horizontal movement"],
    "zoom_in": ["zoom in", "dolly zoom", "push in"],
    "zoom_out": ["zoom out", "pull back", "reveal shot"],
    "tracking": ["tracking shot", "follow cam", "gimbal movement"],
    "handheld": ["handheld", "shaky cam", "documentary style", "raw footage"],
}

# 情绪 → 素材风格关键词
EMOTION_STYLE_KEYWORDS: dict[str, list[str]] = {
    "surprise": ["dramatic reveal", "shocking", "highlight moment"],
    "curiosity": ["mysterious", "intriguing", "discovery"],
    "frustration": ["dark mood", "struggle", "gritty"],
    "confidence": ["professional", "polished", "slick"],
    "trust": ["warm interaction", "genuine", "testimonial"],
    "excitement": ["energetic", "vibrant", "explosive color"],
    "enthusiasm": ["celebratory", "triumphant", "uplifting"],
    "urgency": ["fast paced", "countdown", "intense"],
    "neutral": ["clean", "minimal", "simple background"],
}

# 构图 → 关键词映射
COMPOSITION_KEYWORDS: dict[str, list[str]] = {
    "center": ["centered", "symmetrical", "head on"],
    "rule_of_thirds": ["rule of thirds", "off center", "negative space"],
    "leading_lines": ["leading lines", "perspective", "depth"],
    "symmetry": ["symmetrical", "mirrored", "balanced composition"],
}


# ═══════════════════════════════════════════════════════════════════════════
# AssetQueryGenerator
# ═══════════════════════════════════════════════════════════════════════════

class AssetQueryGenerator:
    """为分镜表的每个 ShotSpec 自动生成素材搜索查询。

    生成策略（优先级从高到低）：
        1. 使用 ShotSpec.keywords_for_asset_search（已有手动关键词）
        2. scene_description 语义分词
        3. shot_type + color_temp + camera_motion 组合关键词
        4. emotion_target → 素材风格关键词

    Usage:
        gen = AssetQueryGenerator()
        queries = gen.generate_queries(storyboard.shots)
        # 可选：执行搜索
        matches = gen.search_all(queries)
        # 回填到 shots
        gen.backfill_assets(storyboard.shots, matches)
    """

    def __init__(
        self,
        top_k: int = 3,
        search_mode: str = "hybrid",
        enable_english_keywords: bool = True,
    ) -> None:
        """初始化生成器。

        Args:
            top_k: 每个镜头返回的素材数量.
            search_mode: 搜索模式 — 'keyword' / 'semantic' / 'hybrid'.
            enable_english_keywords: 是否生成英文关键词（提高素材库匹配率）.
        """
        self.top_k = top_k
        self.search_mode = search_mode
        self.enable_english_keywords = enable_english_keywords

    # ── 公共接口 ──────────────────────────────────────────────────

    def generate_queries(self, shots: list[ShotSpec]) -> list[AssetQuery]:
        """为每个 ShotSpec 生成 AssetQuery。

        Args:
            shots: 分镜列表.

        Returns:
            AssetQuery 列表，与 shots 一一对应.
        """
        queries: list[AssetQuery] = []
        for shot in shots:
            query = self._build_query(shot)
            queries.append(query)
            logger.debug(
                f"Shot#{shot.shot_id}: {len(query.keywords)} keywords → "
                f"{query.keywords[:3]}..."
            )
        logger.info(f"素材查询生成完成: {len(queries)} 条")
        return queries

    def generate_for_storyboard(self, storyboard: Storyboard) -> list[AssetQuery]:
        """为整个 Storyboard 生成查询。

        Args:
            storyboard: 分镜表.

        Returns:
            AssetQuery 列表.
        """
        return self.generate_queries(storyboard.shots)

    def search_all(
        self,
        queries: list[AssetQuery],
        searcher: Optional[Any] = None,
    ) -> list[list[AssetMatch]]:
        """对一组查询执行素材搜索。

        Args:
            queries: 查询列表.
            searcher: 素材库搜索器实例。为 None 时尝试从 src.assets.searcher 导入.

        Returns:
            嵌套列表：queries[i] → [AssetMatch, ...].
        """
        if searcher is None:
            try:
                from src.assets.searcher import search_similar
                searcher = search_similar
            except ImportError:
                logger.warning("素材库搜索模块不可用，跳过搜索")
                return [[] for _ in queries]

        all_matches: list[list[AssetMatch]] = []
        for query in queries:
            try:
                results = searcher(
                    query=" ".join(query.keywords[:5]),
                    top_k=query.top_k,
                )
                matches = [
                    AssetMatch(
                        query=query,
                        file_path=r.get("file_path", r.get("path", "")),
                        score=r.get("score", r.get("similarity", 0.0)),
                        media_type=r.get("media_type", ""),
                        duration_sec=r.get("duration_sec", 0.0),
                        resolution=r.get("resolution", ""),
                        source=r.get("source", ""),
                        thumbnail_path=r.get("thumbnail_path", ""),
                    )
                    for r in results
                ]
                all_matches.append(matches)
                if matches:
                    logger.debug(
                        f"Shot#{query.shot_id}: 命中 {len(matches)} 条, "
                        f"top={Path(matches[0].file_path).name}"
                    )
            except Exception as exc:
                logger.warning(f"Shot#{query.shot_id} 搜索失败: {exc}")
                all_matches.append([])

        total_hits = sum(len(m) for m in all_matches)
        hit_shots = sum(1 for m in all_matches if m)
        logger.info(f"素材搜索完成: {hit_shots}/{len(queries)} 镜命中 ({total_hits} 条总计)")
        return all_matches

    def backfill_assets(
        self,
        shots: list[ShotSpec],
        matches: list[list[AssetMatch]],
    ) -> list[ShotSpec]:
        """将匹配结果回填到 ShotSpec 的 asset_path / asset_fallback。

        Args:
            shots: 原始分镜列表.
            matches: 搜索结果列表，与 shots 一一对应.

        Returns:
            回填后的 shots（原地修改）.
        """
        for shot, match_list in zip(shots, matches):
            if not match_list:
                logger.debug(f"Shot#{shot.shot_id}: 无匹配素材")
                continue
            shot.asset_path = match_list[0].file_path
            if len(match_list) > 1:
                shot.asset_fallback = match_list[1].file_path
            logger.info(
                f"Shot#{shot.shot_id}: 素材={Path(shot.asset_path).name}, "
                f"备选={Path(shot.asset_fallback).name if shot.asset_fallback else '无'}"
            )
        return shots

    # ── 内部构建逻辑 ──────────────────────────────────────────────

    def _build_query(self, shot: ShotSpec) -> AssetQuery:
        """根据单个 ShotSpec 构建 AssetQuery。

        关键词生成顺序：
        1. 已有的 keywords_for_asset_search
        2. scene_description 分词
        3. shot_type 关键词
        4. color_temp 关键词
        5. camera_motion 关键词
        6. emotion_target 关键词

        Args:
            shot: 分镜规格.

        Returns:
            AssetQuery.
        """
        keywords: list[str] = []

        # 1. 优先使用已有的手动关键词
        if shot.keywords_for_asset_search:
            keywords.extend(shot.keywords_for_asset_search)

        # 2. 从 scene_description 提取词汇
        if shot.scene_description:
            desc_keywords = self._extract_keywords_from_description(
                shot.scene_description
            )
            keywords.extend(desc_keywords)

        # 3. 景别关键词
        shot_kw = SHOT_TYPE_KEYWORDS.get(shot.shot_type, [])
        keywords.extend(shot_kw)

        # 4. 色调关键词
        color_kw = COLOR_TEMP_KEYWORDS.get(shot.color_temp, [])
        keywords.extend(color_kw)

        # 5. 运镜关键词
        motion_kw = CAMERA_MOTION_KEYWORDS.get(shot.camera_motion, [])
        keywords.extend(motion_kw)

        # 6. 情绪关键词
        emotion_kw = EMOTION_STYLE_KEYWORDS.get(shot.emotion_target, [])
        keywords.extend(emotion_kw)

        # 7. 构图关键词
        comp_kw = COMPOSITION_KEYWORDS.get(shot.composition, [])
        keywords.extend(comp_kw)

        # 去重（保序）
        seen: set[str] = set()
        deduped: list[str] = []
        for kw in keywords:
            kw_lower = kw.lower().strip()
            if kw_lower and kw_lower not in seen:
                seen.add(kw_lower)
                deduped.append(kw)

        # 如果启用英文，确保有英文关键词
        if self.enable_english_keywords and deduped:
            has_english = any(ord(c) < 128 for c in " ".join(deduped))
            if not has_english:
                # 追加英文 fallback
                deduped.append(f"{shot.shot_type} shot")

        return AssetQuery(
            shot_id=shot.shot_id,
            keywords=deduped,
            media_types=["video", "image"],
            min_duration_sec=shot.duration_sec * 0.5,  # 素材时长至少为镜头一半
            color_palette=[],
            composition_hint=shot.composition,
            search_mode=self.search_mode,
            top_k=self.top_k,
        )

    def _extract_keywords_from_description(self, description: str) -> list[str]:
        """从场景描述文本中提取关键词。

        简单策略：按标点/空格分词，过滤短词和停用词。

        Args:
            description: 场景描述文本.

        Returns:
            关键词列表.
        """
        import re

        stopwords: set[str] = {
            "的", "了", "是", "在", "和", "与", "或", "及", "等",
            "the", "a", "an", "is", "in", "on", "at", "to", "for",
            "with", "and", "or", "of", "by",
        }

        # 中英文分词（简单按非中文/非字母切分）
        tokens = re.findall(r"[一-鿿]+|[a-zA-Z]+", description)
        keywords: list[str] = []
        for token in tokens:
            if len(token) <= 1:
                continue
            if token.lower() in stopwords:
                continue
            keywords.append(token)

        return keywords


# ═══════════════════════════════════════════════════════════════════════════
# 便捷函数
# ═══════════════════════════════════════════════════════════════════════════

def generate_asset_queries(
    shots: list[ShotSpec],
    top_k: int = 3,
    search_mode: str = "hybrid",
) -> list[AssetQuery]:
    """便捷函数：为分镜列表生成素材搜索关键词。

    Args:
        shots: 分镜列表.
        top_k: 每镜返回素材数.
        search_mode: 搜索模式.

    Returns:
        AssetQuery 列表.
    """
    generator = AssetQueryGenerator(top_k=top_k, search_mode=search_mode)
    return generator.generate_queries(shots)


def search_and_backfill(
    storyboard: Storyboard,
    top_k: int = 3,
    searcher: Optional[Any] = None,
) -> Storyboard:
    """便捷函数：搜索素材并回填到分镜表。

    这是一个"一键式"函数：生成关键词 → 搜索素材 → 回填路径。

    Args:
        storyboard: 分镜表.
        top_k: 每镜返回素材数.
        searcher: 素材库搜索器.

    Returns:
        回填后的分镜表（原地修改）.
    """
    generator = AssetQueryGenerator(top_k=top_k)
    queries = generator.generate_for_storyboard(storyboard)
    matches = generator.search_all(queries, searcher=searcher)
    generator.backfill_assets(storyboard.shots, matches)

    storyboard.asset_queries = queries  # type: ignore[attr-defined]
    storyboard.asset_matches = matches  # type: ignore[attr-defined]

    logger.info(
        f"素材搜索回填完成: "
        f"{sum(1 for s in storyboard.shots if s.asset_path)}/{len(storyboard.shots)} 镜有素材"
    )
    return storyboard
