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

from .data_models import AssetMatch, AssetQuery, ShotSpec, Storyboard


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

# ═══════════════════════════════════════════════════════════════
# Phase 2.3.4: canonical segment helpers
# ═══════════════════════════════════════════════════════════════

def _canonical_segment_key(parent_path: str, start_sec: float, end_sec: float) -> str:
    """Generate a canonical key for a physical video segment.

    Uses normalized absolute path + rounded time boundaries.
    Two clips with the same key are the exact same physical footage.
    """
    norm = parent_path.replace("\\", "/")
    return f"{norm}|{start_sec:.1f}|{end_sec:.1f}"


def _has_overlap(parent_path: str, start: float, end: float,
                 used_segments: list[tuple[str, float, float]],
                 threshold: float = 0.6) -> bool:
    """Check if a segment overlaps with any already-used segments from the same parent.

    Args:
        parent_path: normalized absolute path of the candidate parent.
        start, end: candidate segment boundaries.
        used_segments: list of (parent_path, start, end) already consumed.
        threshold: overlap ratio above which the candidate is considered a duplicate.

    Returns True if overlap_ratio >= threshold for any used segment from the same parent.
    """
    norm = parent_path.replace("\\", "/")
    cand_dur = end - start
    if cand_dur <= 0:
        return False

    for upath, ustart, uend in used_segments:
        unorm = upath.replace("\\", "/")
        if unorm != norm:
            continue
        # Compute overlap
        overlap_start = max(start, ustart)
        overlap_end = min(end, uend)
        overlap = max(0.0, overlap_end - overlap_start)
        min_dur = min(cand_dur, uend - ustart)
        if min_dur <= 0:
            continue
        ratio = overlap / min_dur
        if ratio >= threshold:
            return True
    return False


def _expand_clip_range(parent_path: str, start: float, end: float,
                       required_dur: float) -> tuple[float | None, float | None]:
    """Phase 2.3.4: try to expand a clip segment within the same parent video.

    Probes the parent video for total duration, then expands outward
    from the current segment boundaries to meet required_dur.

    Returns (new_start, new_end) or (None, None) if expansion impossible.
    """
    try:
        from src.assets.clip_analyzer import probe_video
        info = probe_video(parent_path)
        total_dur = info.get("duration", 0)
        if total_dur <= 0:
            return None, None
        # Current clip is at [start, end]. Try expanding outward.
        deficit = required_dur - (end - start)
        if deficit <= 0:
            return start, end  # already sufficient
        # Expand equally on both sides, clamped to [0, total_dur]
        expand_each = deficit / 2.0
        new_start = max(0.0, start - expand_each)
        new_end = min(total_dur, end + expand_each)
        # If still not enough, push all remaining to the side with room
        remaining = required_dur - (new_end - new_start)
        if remaining > 0.05:
            # Try expanding start further
            extra_start = max(0.0, new_start - remaining)
            if new_start - extra_start >= remaining - 0.05:
                new_start = extra_start
            else:
                # Try expanding end further
                new_end = min(total_dur, new_end + remaining)
        new_dur = new_end - new_start
        if new_dur >= required_dur - 0.2:
            return round(new_start, 1), round(new_end, 1)
        return None, None
    except Exception:
        return None, None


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
        top_k: int = 10,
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
        asset_domain: str = "",
        prefer_tag: str = "",
        exclude_tag: str = "",
        shots: Optional[list] = None,
        hard_subtitle_policy: str = "keep",
    ) -> list[list[AssetMatch]]:
        """对一组查询执行素材搜索。

        Args:
            queries: 查询列表.
            searcher: 素材库搜索器实例。为 None 时尝试从 src.assets.searcher 导入.
            shots: Optional ShotSpec list for required_tags/forbidden_tags access.
            hard_subtitle_policy: "keep" or "reject" for hard_subtitle assets.

        Returns:
            嵌套列表：queries[i] → [AssetMatch, ...].
        """
        # ── Phase 2.3.2: scenery domain → batch search ──
        if asset_domain == "scenery":
            return self._search_scenery_batch(
                queries=queries,
                prefer_tag=prefer_tag,
                exclude_tag=exclude_tag,
                shots=shots,
                hard_subtitle_policy=hard_subtitle_policy,
            )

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
                media_filter = query.media_types[0] if query.media_types else None
                results = searcher(
                    query=" ".join(query.keywords[:5]),
                    top_k=max(query.top_k, 10),
                    media_type=media_filter,
                    asset_domain=asset_domain,
                    library_type="production",
                    prefer_tag=prefer_tag,
                    exclude_tag=exclude_tag,
                )

                matches = []
                for r in results:
                    if not isinstance(r, dict):
                        continue
                    fp = r.get("file_path") or r.get("parent_video") or r.get("path", "")
                    if not fp:
                        continue
                    start_s = r.get("start_time") or r.get("start_sec") or r.get("clip_start_sec") or 0.0
                    end_s = r.get("end_time") or r.get("end_sec") or r.get("clip_end_sec") or 0.0
                    dur = (end_s - start_s) if (end_s > start_s) else r.get("duration_sec", 0.0)
                    matches.append(AssetMatch(
                        query=query,
                        file_path=fp,
                        score=r.get("score", r.get("similarity", 0.0)),
                        media_type=r.get("media_type", "video"),
                        duration_sec=dur,
                        resolution=r.get("resolution", ""),
                        source=r.get("source", ""),
                        thumbnail_path=r.get("thumbnail_path", ""),
                        quality_flags=r.get("quality_flags", []),
                        visual_tags=r.get("visual_tags") or r.get("tags", []),
                        clip_id=r.get("clip_id", ""),
                        clip_start_sec=float(start_s),
                        clip_end_sec=float(end_s),
                        retrieval_backend=r.get("retrieval_backend", "CLIP_INDEX"),
                    ))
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

    # ── Phase 2.3.2: batch scenery search ────────────────────────

    def _search_scenery_batch(
        self,
        queries: list[AssetQuery],
        prefer_tag: str = "",
        exclude_tag: str = "",
        shots: Optional[list] = None,
        hard_subtitle_policy: str = "keep",
    ) -> list[list[AssetMatch]]:
        """Batch search for scenery domain: CLIP_SLICE_INDEX → METADATA_FALLBACK."""
        from src.assets.clip_analyzer import (
            search_clips_batch, search_clips_metadata,
            get_model_load_count, reset_model_load_count,
        )

        # Build shot_id → (required_tags, forbidden_tags) lookup from shots
        tag_lookup: dict[int, tuple[list, list]] = {}
        if shots:
            for s in shots:
                sid = getattr(s, "shot_id", 0)
                req = getattr(s, "required_tags", []) or []
                forbid = getattr(s, "forbidden_tags", []) or []
                tag_lookup[sid] = (list(req), list(forbid))

        # Prepare batch queries
        batch_queries = []
        for q in queries:
            qt = " ".join(q.keywords[:5]) if q.keywords else ""
            req, forbid = tag_lookup.get(q.shot_id, ([], []))
            batch_queries.append((q.shot_id, qt, req, forbid))

        # ── Try CLIP batch first ──
        try:
            results, stats = search_clips_batch(
                batch_queries,
                top_k=max(queries[0].top_k, 10) if queries else 10,
                domain="scenery",
                prefer_tags=prefer_tag,
                exclude_tags=exclude_tag,
                strict_quality=True,
                hard_subtitle_policy=hard_subtitle_policy,
            )
        except Exception as exc:
            logger.warning(f"CLIP batch search exception: {exc}")
            results, stats = {}, {"backend": "CLIP_SLICE_INDEX", "error": str(exc)}

        backend_used = stats.get("backend", "CLIP_SLICE_INDEX")

        # ── Fallback to metadata if CLIP failed ──
        if stats.get("error") or not any(results.values()):
            logger.info(
                f"Search backend: METADATA_FALLBACK\n"
                f"Fallback reason: CLIP unavailable, {stats.get('error', '0 results')}"
            )
            try:
                results, stats = search_clips_metadata(
                    batch_queries,
                    top_k=max(queries[0].top_k, 10) if queries else 10,
                    domain="scenery",
                    prefer_tags=prefer_tag,
                    exclude_tags=exclude_tag,
                    strict_quality=True,
                    hard_subtitle_policy=hard_subtitle_policy,
                )
                backend_used = "METADATA_FALLBACK"
            except Exception as exc:
                logger.warning(f"Metadata fallback also failed: {exc}")
                results, stats = {}, {"backend": "METADATA_FALLBACK", "error": str(exc)}
        else:
            logger.info("Search backend: CLIP_SLICE_INDEX")

        # ── Convert to list[list[AssetMatch]] ──
        all_matches: list[list[AssetMatch]] = []
        for q in queries:
            clip_results = results.get(q.shot_id, [])
            matches = []
            for r in clip_results:
                if not isinstance(r, dict):
                    continue
                fp = r.get("file_path") or r.get("parent_video") or ""
                if not fp:
                    continue
                start_s = r.get("start_time") or 0.0
                end_s = r.get("end_time") or 0.0
                dur = (end_s - start_s) if (end_s > start_s) else 0.0
                matches.append(AssetMatch(
                    query=q,
                    file_path=fp,
                    score=r.get("score", 0.0),
                    media_type="video",
                    duration_sec=dur,
                    resolution=r.get("resolution", ""),
                    source="clip_index",
                    thumbnail_path="",
                    quality_flags=[k for k, v in r.get("quality", {}).items() if v],
                    visual_tags=r.get("visual_tags", []),
                    clip_id=r.get("clip_id", ""),
                    clip_start_sec=float(start_s),
                    clip_end_sec=float(end_s),
                    retrieval_backend=backend_used,
                ))
            all_matches.append(matches)

        # ── Retrieval summary ──
        total_hits = sum(len(m) for m in all_matches)
        hit_shots = sum(1 for m in all_matches if m)
        model_loads = get_model_load_count()
        metadata_hits = sum(1 for m in all_matches if m and
                           getattr(m[0], "retrieval_backend", "") == "METADATA_FALLBACK")
        logger.info(
            f"Retrieval summary:\n"
            f"  clip_queries={len(queries)}\n"
            f"  clip_model_loads={model_loads}\n"
            f"  clip_results={total_hits}\n"
            f"  metadata_fallback_results={metadata_hits}\n"
            f"  backend={backend_used}"
        )
        logger.info(f"素材搜索完成: {hit_shots}/{len(queries)} 镜命中 ({total_hits} 条总计)")
        return all_matches

    def backfill_assets(
        self,
        shots: list[ShotSpec],
        matches: list[list[AssetMatch]],
    ) -> list[ShotSpec]:
        """Phase 2.3.4: diversity-aware backfill with canonical segment dedup,
        overlap detection, parent limit, and duration validation."""
        import random
        from pathlib import Path as Pth

        VIDEO_FIRST = {"close_up", "medium", "wide", "product_show", "action", "scene"}
        TEXT_ONLY = {"text_overlay", "background"}
        FORBIDDEN = {"test_photos", "test_0", "test_1", "test_2"}
        used_asset_paths: set[str] = set()
        used_clip_ids: set[str] = set()
        # Phase 2.3.4: canonical segment keys + parent tracking
        used_segment_keys: set[str] = set()
        used_segments: list[tuple[str, float, float]] = []  # (parent_resolved, start, end)
        parent_use_count: dict[str, int] = {}

        # Phase 1.2: global BGM + SFX pools
        global_bgm = self._pick_global_bgm()
        sfx_pool = self._pick_sfx_candidates()
        self._global_bgm = global_bgm
        self._sfx_pool = sfx_pool

        for shot, match_list in zip(shots, matches):
            if not match_list:
                logger.debug(f"Shot#{shot.shot_id}: no matches")
                continue

            prefer_video = shot.shot_type in VIDEO_FIRST
            allow_image = shot.shot_type in TEXT_ONLY

            # Validate + score candidates
            valid = []
            for m in match_list:
                mp = Pth(m.file_path)
                if not mp.exists():
                    continue
                path_str = str(mp.resolve()).replace("\\", "/")
                if any(fb in path_str for fb in FORBIDDEN):
                    continue
                # Watermark penalty
                wm = self._watermark_penalty(m.file_path)
                if wm > 0:
                    m.score = max(0.01, m.score - wm)
                # Phase 2.3.4: canonical segment dedup — hard exclude exact matches
                cid = getattr(m, 'clip_id', '')
                cstart = getattr(m, 'clip_start_sec', 0.0) or 0.0
                cend = getattr(m, 'clip_end_sec', 0.0) or 0.0
                seg_key = _canonical_segment_key(path_str, cstart, cend) if (cstart < cend) else ""
                if seg_key and seg_key in used_segment_keys:
                    continue  # exact duplicate physical segment — hard exclude
                # Phase 2.3.4: overlap check with already-used segments
                if seg_key and _has_overlap(path_str, cstart, cend, used_segments, threshold=0.6):
                    continue  # overlapping segment — hard exclude
                # Phase 2.2.2: clip_id dedup penalty (weaker now — canonical key is primary)
                if cid and cid in used_clip_ids:
                    m.score = max(0.01, m.score - 0.30)
                elif m.file_path in used_asset_paths:
                    m.score = max(0.01, m.score - 0.15)
                # Phase 2.3.4: parent diversity — prefer unused parents
                parent_key = path_str  # resolved normalized path
                if parent_use_count.get(parent_key, 0) >= 1:
                    m.score = max(0.01, m.score - 0.25)  # penalty for reusing parent
                # Visual tag bonus for scenery domain
                vtags = getattr(m, 'visual_tags', [])
                if vtags:
                    req_set = set(getattr(shot, 'required_tags', []))
                    pref_set = set(getattr(shot, 'prefer_tag', "").split(","))
                    if req_set & set(vtags):
                        m.score = min(1.0, m.score + 0.05)
                    elif pref_set & set(vtags):
                        m.score = min(1.0, m.score + 0.03)
                # media_type gate
                if prefer_video and not allow_image and m.media_type != "video":
                    continue
                valid.append(m)

            if not valid:
                logger.warning(f"Shot#{shot.shot_id}: no valid asset after filtering")
                continue

            valid.sort(key=lambda m: m.score, reverse=True)

            # Phase 2.3.4: duration-aware selection — iterate candidates until one meets duration
            best = None
            fb = None
            reason = ""
            for attempt_idx, candidate in enumerate(valid):
                cstart = getattr(candidate, 'clip_start_sec', 0.0) or 0.0
                cend = getattr(candidate, 'clip_end_sec', 0.0) or 0.0
                available_dur = cend - cstart if cend > cstart else (candidate.duration_sec or 0)
                shot_dur = shot.duration_sec
                dur_ok = available_dur >= shot_dur - 0.2 if (cstart < cend) else (available_dur >= shot_dur - 0.2)

                parent_key = str(Pth(candidate.file_path).resolve()).replace("\\", "/")

                # Phase 2.3.4: if duration too short, try expanding range within parent
                if not dur_ok and cstart < cend:
                    expanded_start, expanded_end = _expand_clip_range(
                        candidate.file_path, cstart, cend, shot_dur
                    )
                    if expanded_start is not None:
                        expanded_dur = expanded_end - expanded_start
                        # Check expanded range doesn't overlap used segments from same parent
                        if _has_overlap(parent_key, expanded_start, expanded_end,
                                       used_segments, threshold=0.6):
                            logger.info(
                                f"Shot#{shot.shot_id}: expanded range {expanded_start:.1f}-{expanded_end:.1f}s "
                                f"overlaps existing segment — constrained expansion not possible"
                            )
                        elif expanded_dur >= shot_dur - 0.2:
                            logger.info(
                                f"Shot#{shot.shot_id}: expanded range {cstart:.1f}-{cend:.1f}s "
                                f"→ {expanded_start:.1f}-{expanded_end:.1f}s "
                                f"({available_dur:.1f}s → {expanded_dur:.1f}s)"
                            )
                            # Update candidate with expanded range
                            candidate.clip_start_sec = expanded_start
                            candidate.clip_end_sec = expanded_end
                            cstart, cend = expanded_start, expanded_end
                            available_dur = expanded_dur
                            dur_ok = True

                if not dur_ok:
                    logger.info(
                        f"Shot#{shot.shot_id}: candidate #{attempt_idx+1} {Path(candidate.file_path).name} "
                        f"required_duration={shot_dur:.1f}s available_duration={available_dur:.1f}s "
                        f"duration_check=FAIL — trying next"
                    )
                    continue

                # Check parent reuse limit
                parent_count = parent_use_count.get(parent_key, 0)
                if parent_count >= 2:
                    logger.info(
                        f"Shot#{shot.shot_id}: candidate #{attempt_idx+1} {Path(candidate.file_path).name} "
                        f"parent already used {parent_count} times — trying next"
                    )
                    continue
                elif parent_count >= 1:
                    logger.warning(
                        f"[WARN] parent reuse fallback: shot#{shot.shot_id} reusing "
                        f"{Path(candidate.file_path).name} (used {parent_count}x already)"
                    )

                # Accept this candidate
                best = candidate
                fb = valid[attempt_idx + 1] if attempt_idx + 1 < len(valid) else None
                reason = f"duration-ok: {available_dur:.1f}s >= {shot_dur:.1f}s"
                logger.info(
                    f"Shot#{shot.shot_id}: required_duration={shot_dur:.1f}s "
                    f"available_duration={available_dur:.1f}s duration_check=PASS"
                )
                break

            if best is None:
                # All candidates failed duration or parent checks
                logger.warning(
                    f"Shot#{shot.shot_id}: all {len(valid)} candidates failed duration/parent checks — "
                    f"leaving shot missing"
                )
                shot.asset_reason = f"missing: no candidate meets duration >= {shot.duration_sec:.1f}s"
                continue

            # Track usage with canonical segment key
            reused = best.file_path in used_asset_paths
            best_clip_id = getattr(best, 'clip_id', '')
            best_start = getattr(best, 'clip_start_sec', 0.0) or 0.0
            best_end = getattr(best, 'clip_end_sec', 0.0) or 0.0
            parent_key = str(Pth(best.file_path).resolve()).replace("\\", "/")

            if reused:
                logger.info(f"Shot#{shot.shot_id}: reused asset due to insufficient candidates: {Path(best.file_path).name}")
            used_asset_paths.add(best.file_path)
            if best_clip_id:
                used_clip_ids.add(best_clip_id)
            if best_start < best_end:
                seg_key = _canonical_segment_key(parent_key, best_start, best_end)
                used_segment_keys.add(seg_key)
                used_segments.append((parent_key, best_start, best_end))
            parent_use_count[parent_key] = parent_use_count.get(parent_key, 0) + 1

            # Phase 2.1: validate against required_tags / forbidden_tags / hard_subtitle
            req_tags = getattr(shot, 'required_tags', [])
            forbid_tags = getattr(shot, 'forbidden_tags', [])
            allow_hs = getattr(shot, 'allow_hard_subtitle', False)
            is_scenery = getattr(shot, '_asset_domain', '') == 'scenery' or \
                         'scenery' in best.file_path.replace("\\", "/").lower()
            best_path_lower = best.file_path.replace("\\", "/").lower()

            # Check path matches at least one required tag category
            if req_tags:
                path_matched = any(f"/{rt}/" in best_path_lower for rt in req_tags)
                if not path_matched:
                    # Try to find a better match among valid candidates
                    better = None
                    for m in valid[1:]:
                        mp = m.file_path.replace("\\", "/").lower()
                        if not any(f"/{rt}/" in mp for rt in req_tags):
                            continue
                        # Phase 2.3.4: duration check for replacement
                        ms = getattr(m, 'clip_start_sec', 0.0) or 0.0
                        me = getattr(m, 'clip_end_sec', 0.0) or 0.0
                        m_dur = me - ms if me > ms else (m.duration_sec or 0)
                        if m_dur < shot.duration_sec - 0.2:
                            continue  # replacement too short
                        better = m; break
                    if better:
                        logger.info(
                            f"Shot#{shot.shot_id}: tag-matched replacement: "
                            f"{Path(better.file_path).name} (matched required_tags={req_tags})"
                        )
                        best = better
                        shot.asset_score = best.score
                        if getattr(best, 'clip_id', ''):
                            used_clip_ids.add(getattr(best, 'clip_id', ''))
                    elif is_scenery:
                        # Phase 2.2.2: scenery domain — allow fallback to clean scenery clips
                        logger.info(
                            f"Shot#{shot.shot_id}: scenery fallback — "
                            f"no exact tag match, using best clean clip"
                        )
                        shot.asset_reason = "fallback: clean scenery clip, tag weak match"
                        # best stays as current selection
                    else:
                        logger.warning(
                            f"Shot#{shot.shot_id}: no asset matches required_tags={req_tags} "
                            f"— leaving shot missing (not falling back to untagged)"
                        )
                        shot.asset_reason = f"missing: no asset for required_tags={req_tags}"
                        continue

            # Check forbidden tags
            if forbid_tags:
                hit_forbid = any(ft.lower() in best_path_lower for ft in forbid_tags)
                if hit_forbid:
                    logger.warning(
                        f"Shot#{shot.shot_id}: selected asset hits forbidden_tags={forbid_tags} "
                        f"— rejected {Path(best.file_path).name}"
                    )
                    shot.asset_reason = f"missing: all candidates hit forbidden_tags={forbid_tags}"
                    continue

            # Phase 2.1.1: block hard_subtitle in short_drama_commentary/voiceover
            allow_hard_sub = getattr(shot, 'allow_hard_subtitle', False)
            best_qf = getattr(best, 'quality_flags', [])
            if not allow_hard_sub and "hard_subtitle" in best_qf:
                # Try to find an alternative without hard_subtitle
                alt = None
                for m in valid[1:]:
                    mqf = getattr(m, 'quality_flags', [])
                    if "hard_subtitle" not in mqf:
                        alt = m; break
                if alt:
                    logger.info(
                        f"Shot#{shot.shot_id}: replacing hard_subtitle asset {Path(best.file_path).name} "
                        f"with clean alternative {Path(alt.file_path).name}"
                    )
                    best = alt
                    shot.asset_score = best.score
                else:
                    logger.warning(
                        f"Shot#{shot.shot_id}: no clean (non-hard_subtitle) asset available — "
                        f"leaving shot missing"
                    )
                    shot.asset_reason = "missing: all candidates have hard_subtitle"
                    continue

            shot.asset_path = best.file_path
            shot.asset_fallback = fb.file_path if fb else ""
            shot.asset_media_type = best.media_type
            shot.asset_score = best.score
            shot.asset_reason = reason
            shot.asset_muted = True

            # Phase 2.2: clip-level subclip takes priority over random slicing
            clip_start = getattr(best, 'clip_start_sec', 0.0) or 0.0
            clip_end = getattr(best, 'clip_end_sec', 0.0) or 0.0
            if clip_start < clip_end:
                shot.asset_start_sec = clip_start
                shot.asset_end_sec = clip_end
                shot._clip_id = getattr(best, 'clip_id', '')
                shot._retrieval_backend = getattr(best, 'retrieval_backend', '')
                shot._visual_tags = list(getattr(best, 'visual_tags', []))
            elif best.media_type == "video" and best.duration_sec > shot.duration_sec + 0.5:
                max_start = max(0.0, best.duration_sec - shot.duration_sec)
                seed = (shot.shot_id * 137 + len(used_asset_paths) * 41) % 100
                shot.asset_start_sec = round(max_start * seed / 100.0, 1)
                shot.asset_end_sec = round(shot.asset_start_sec + shot.duration_sec, 1)
            else:
                shot.asset_start_sec = 0.0
                shot.asset_end_sec = 0.0

            # Phase 1.3: SFX for first shot (hook) and last shot (cta)
            if sfx_pool:
                total_shots = len(shots)
                if shot.shot_id == 1 and len(sfx_pool) >= 1:
                    shot._sfx = sfx_pool[0]
                elif shot.shot_id == total_shots and len(sfx_pool) >= 2:
                    shot._sfx = sfx_pool[1]

            subclip_info = ""
            if shot.asset_start_sec > 0:
                subclip_info = f"subclip={shot.asset_start_sec:.1f}-{shot.asset_end_sec:.1f}s "
            logger.info(
                f"Shot#{shot.shot_id}: selected video: {Path(shot.asset_path).name} "
                f"score={shot.asset_score:.3f} {subclip_info}"
                f"({shot.asset_media_type}, {shot.asset_reason})"
            )

        return shots

    def _pick_global_bgm(self) -> str:
        """Pick one BGM from assets table."""
        try:
            from src.db import get_session
            from src.models import Asset
            s = get_session()
            # Prefer bgm dir
            candidates = s.query(Asset).filter(
                Asset.media_type == "audio",
                Asset.file_path.like("%bgm%")
            ).all()
            if not candidates:
                candidates = s.query(Asset).filter(Asset.media_type == "audio").all()
            s.close()
            if candidates:
                chosen = candidates[0].file_path
                logger.info(f"Global BGM selected: {Path(chosen).name}")
                return chosen
        except Exception as e:
            logger.warning(f"BGM selection failed: {e}")
        return ""

    def _pick_sfx_candidates(self) -> list[str]:
        """Pick SFX from assets/sfx."""
        try:
            from src.db import get_session
            from src.models import Asset
            s = get_session()
            candidates = s.query(Asset).filter(
                Asset.media_type == "audio",
                Asset.file_path.like("%sfx%")
            ).all()
            s.close()
            if candidates:
                paths = [c.file_path for c in candidates]
                logger.info(f"SFX assets found: {len(paths)} files")
                return paths
        except Exception:
            pass
        logger.info("No SFX assets found, skipped.")
        return []

    def _watermark_penalty(self, file_path: str) -> float:
        """Check for watermark keywords in path."""
        try:
            from src.config import get_config
            cfg = get_config()
            keywords = cfg.assets.get("watermark_keywords", [])
            penalty = float(cfg.assets.get("watermark_penalty", 0.2))
            path_lower = file_path.lower()
            for kw in keywords:
                if kw.lower() in path_lower:
                    logger.debug(f"Watermark penalty: {Pth(file_path).name} (matched '{kw}')")
                    return penalty
        except Exception:
            pass
        return 0.0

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
            media_types=self._media_types_for_shot(shot),
            min_duration_sec=shot.duration_sec * 0.5,  # 素材时长至少为镜头一半
            color_palette=[],
            composition_hint=shot.composition,
            search_mode=self.search_mode,
            top_k=self.top_k,
        )

    def _media_types_for_shot(self, shot: ShotSpec) -> list[str]:
        """根据 shot_type 决定优先搜索的媒体类型。

        Phase 1.1: close_up/medium/wide/product_show 优先 video，
        text_overlay/background 才允许 image。
        """
        VIDEO_FIRST = {"close_up", "medium", "wide", "product_show", "action", "scene"}
        if shot.shot_type in VIDEO_FIRST:
            return ["video"]  # 只搜 video，不够时 fallback 由 backfill 处理
        return ["video", "image"]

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
    top_k: int = 10,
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
    top_k: int = 10,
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
    matches = generator.search_all(queries, searcher=searcher, shots=storyboard.shots)
    generator.backfill_assets(storyboard.shots, matches)

    storyboard.asset_queries = queries  # type: ignore[attr-defined]
    storyboard.asset_matches = matches  # type: ignore[attr-defined]

    logger.info(
        f"素材搜索回填完成: "
        f"{sum(1 for s in storyboard.shots if s.asset_path)}/{len(storyboard.shots)} 镜有素材"
    )
    return storyboard
