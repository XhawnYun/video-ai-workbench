"""
Phase 2.2: Asset Intelligence — clip-level video analysis and slicing.

AssetVisionAnalyzer: CLIP-based structured analysis per clip.
VideoClipper: auto-slice long videos into 3-10s semantic clips.
"""
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


def _make_clip_id(parent_video: str, start_sec: float, end_sec: float) -> str:
    """Phase 2.3.1: generate stable clip_id from SHA1 of parent path + time range."""
    key = f"{parent_video.replace(chr(92), '/')}_{start_sec:.2f}_{end_sec:.2f}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


# ═══════════════════════════════════════════════════════════════
# Clip label definitions
# ═══════════════════════════════════════════════════════════════

DOMAIN_TAGS = [
    "scenery.nature", "scenery.city", "scenery.landmark", "scenery.food",
    "scenery.people", "scenery.broll",
    "short_drama.dialogue", "short_drama.conflict", "short_drama.reaction",
    "short_drama.stage", "short_drama.broll",
    "marketing.talking_head", "marketing.product", "marketing.broll",
    "fitness", "tutorial",
]

VISUAL_TAGS = [
    "mountain", "water", "sunset", "aerial", "street", "building",
    "food_plate", "crowd", "portrait", "indoor", "night", "clouds",
    "forest", "beach", "bridge", "temple", "market", "flower",
    "close_up_face", "walking", "cooking", "drone_shot", "timelapse",
]

SHOT_TYPES = ["wide", "medium", "close_up", "aerial", "tracking"]
EMOTIONS = ["peaceful", "energetic", "dramatic", "neutral", "warm", "cold"]

QUALITY_TAGS = [
    "hard_subtitle", "watermark", "low_quality",
    "wrong_domain", "too_short", "too_long", "landscape", "no_audio",
]


class AssetVisionAnalyzer:
    """CLIP-based video clip analyzer — structured metadata per clip."""

    def __init__(self):
        from .indexer import AssetIndexer
        self._indexer = AssetIndexer()
        self._label_embs: dict[str, np.ndarray] = {}
        self._warm_cache()

    def _warm_cache(self):
        """Pre-compute label embeddings."""
        all_labels = DOMAIN_TAGS + VISUAL_TAGS + SHOT_TYPES + EMOTIONS + QUALITY_TAGS
        for label in all_labels:
            self._label_embs[label] = self._indexer.encode_text(label)

    def analyze_frame(self, video_path: str | Path, time_sec: float = 5.0) -> dict:
        """Analyze a single frame/time-point of a video."""
        emb = self._indexer.encode_video_frame(video_path, time_sec=time_sec)
        if emb is None:
            return self._empty_result()

        scores = {}
        for label, label_emb in self._label_embs.items():
            sim = float(np.dot(emb, label_emb) /
                       (np.linalg.norm(emb) * np.linalg.norm(label_emb) + 1e-8))
            scores[label] = round(sim, 4)

        # Classify domain
        domain_scores = {k: v for k, v in scores.items() if k in DOMAIN_TAGS}
        top_domain = max(domain_scores, key=domain_scores.get) if domain_scores else "unknown"

        # Visual tags
        visual = sorted(
            [(k, v) for k, v in scores.items() if k in VISUAL_TAGS and v > 0.15],
            key=lambda x: -x[1]
        )[:5]

        # Shot type
        shot_scores = {k: v for k, v in scores.items() if k in SHOT_TYPES}
        top_shot = max(shot_scores, key=shot_scores.get) if shot_scores else "medium"

        # Emotion
        emotion_scores = {k: v for k, v in scores.items() if k in EMOTIONS}
        top_emotion = max(emotion_scores, key=emotion_scores.get) if emotion_scores else "neutral"

        # Quality — higher threshold to avoid false positives (CLIP isn't good at detection)
        quality = {}
        for tag in QUALITY_TAGS:
            quality[tag] = scores.get(tag, 0) > 0.28

        domain_part = top_domain.split(".", 1)
        return {
            "domain": domain_part[0] if len(domain_part) > 1 else top_domain,
            "category": domain_part[1] if len(domain_part) > 1 else "broll",
            "visual_tags": [t for t, _ in visual],
            "visual_scores": {t: s for t, s in visual},
            "shot_type": top_shot,
            "emotion": top_emotion,
            "quality": quality,
            "resolution": "",  # filled by probe
        }

    @staticmethod
    def _empty_result() -> dict:
        return {
            "domain": "unknown", "category": "unknown",
            "visual_tags": [], "visual_scores": {},
            "shot_type": "medium", "emotion": "neutral",
            "quality": {},
        }


def probe_video(video_path: str | Path) -> dict:
    """Probe video metadata using moviepy (no ffprobe dependency)."""
    info = {"duration": 0.0, "width": 0, "height": 0, "fps": 0.0, "resolution": "?"}
    try:
        from moviepy.editor import VideoFileClip
        v = VideoFileClip(str(video_path))
        info["duration"] = round(v.duration or 0, 1)
        info["width"] = v.size[0] if v.size else 0
        info["height"] = v.size[1] if v.size else 0
        info["resolution"] = f"{info['width']}x{info['height']}" if info["width"] else "?"
        info["fps"] = round(v.fps or 30, 1)
        v.close()
    except Exception as e:
        logger.debug(f"probe_video failed for {Path(video_path).name}: {e}")
    return info


def slice_video(video_path: str | Path, clip_duration: float = 5.0,
                overlap: float = 0.5) -> list[dict]:
    """Auto-slice a video into semantic clips.

    Args:
        video_path: Path to video file.
        clip_duration: Target duration per clip (3-10s recommended).
        overlap: Overlap between adjacent clips (seconds).

    Returns:
        List of clip dicts with clip_id, start_time, end_time.
    """
    probe = probe_video(video_path)
    total_dur = probe.get("duration", 0)
    if total_dur <= 0:
        return []

    # Generate clip segments
    step = clip_duration - overlap
    if step <= 0:
        step = clip_duration

    clips = []
    parent_path = str(Path(video_path).resolve())
    t = 0.0
    clip_idx = 0
    while t < total_dur - 0.5:
        end = min(t + clip_duration, total_dur)
        if end - t < 1.5:
            break  # skip too-short tail
        clip_id = _make_clip_id(parent_path, t, end)
        clips.append({
            "clip_id": clip_id,
            "parent_video": str(video_path),
            "parent_name": Path(video_path).stem[:40],
            "start_time": round(t, 1),
            "end_time": round(end, 1),
            "duration": round(end - t, 1),
            "clip_index": clip_idx,
            "resolution": probe["resolution"],
            "fps": probe["fps"],
        })
        clip_idx += 1
        t += step

    logger.info(f"Sliced {Path(video_path).name}: {len(clips)} clips "
                f"({clip_duration}s each, {total_dur:.0f}s total)")
    return clips


def analyze_and_index_clips(video_path: str | Path,
                            clip_duration: float = 5.0,
                            output_dir: str = "assets/index",
                            shared_analyzer=None) -> list[dict]:
    """Full pipeline: slice video → analyze each clip → save clip index.

    Args:
        shared_analyzer: Optional pre-loaded AssetVisionAnalyzer to reuse across batch.
    """
    clips = slice_video(video_path, clip_duration=clip_duration)
    if not clips:
        return []

    analyzer = shared_analyzer or AssetVisionAnalyzer()
    if not shared_analyzer:
        analyzer._warm_cache()

    for clip in clips:
        mid_time = clip["start_time"] + clip["duration"] / 2
        analysis = analyzer.analyze_frame(clip["parent_video"], time_sec=mid_time)
        clip.update(analysis)
        emb = analyzer._indexer.encode_video_frame(
            clip["parent_video"], time_sec=mid_time
        )
        if emb is not None:
            clip["embedding"] = emb.tolist()

    # Save clip index
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    clip_file = out_dir / "clip_segment_index.json"

    # Load existing clip index or create new
    existing = []
    if clip_file.exists():
        try:
            loaded = json.loads(clip_file.read_text("utf-8"))
            if isinstance(loaded, list):
                existing = loaded
            elif isinstance(loaded, dict):
                existing = loaded.get("clips", loaded.get("records", []))
        except Exception:
            pass

    # Merge: replace clips from same parent, then remove duplicates
    parent = clips[0]["parent_video"] if clips else ""
    existing = [c for c in existing if isinstance(c, dict) and c.get("parent_video") != parent]
    existing.extend(clips)

    # Phase 2.3.1: dedup by clip_id + stats
    seen_ids: set = set()
    deduped = []
    duplicates = 0
    for c in existing:
        cid = c.get("clip_id", "")
        if cid and cid not in seen_ids:
            seen_ids.add(cid)
            deduped.append(c)
        elif cid:
            duplicates += 1
            logger.warning(f"Duplicate clip_id detected: {cid}")
        else:
            deduped.append(c)  # keep entries without clip_id

    clip_file.write_text(json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(
        f"Clip index updated: {clip_file} "
        f"(total={len(deduped)}, unique_ids={len(seen_ids)}, duplicates={duplicates})"
    )

    return clips


def search_clips(query: str, top_k: int = 10, domain: str = "",
                 prefer_tags: str = "", exclude_tags: str = "",
                 strict_quality: bool = True) -> list[dict]:
    """Search clips by semantic query using CLIP embeddings.

    Phase 2.3.2: falls back to metadata search if CLIP model unavailable.

    Returns clip-level results with start_time/end_time.
    """
    clips = _load_clip_segment_index()
    if not clips:
        logger.warning("No clip index found. Run analyze_and_index_clips first.")
        return []

    # ── Try CLIP ──
    try:
        from .indexer import AssetIndexer
        indexer = AssetIndexer()
        indexer._load_model()
        _increment_model_load()
        query_emb = indexer.encode_text(query)
    except (MemoryError, OSError, RuntimeError, ImportError) as e:
        logger.info(
            f"Search backend: METADATA_FALLBACK\n"
            f"Fallback reason: CLIP unavailable, {e}"
        )
        # Fall back to metadata search for single query
        batch_results, _stats = search_clips_metadata(
            queries=[(0, query, [], [])],
            top_k=top_k, domain=domain,
            prefer_tags=prefer_tags, exclude_tags=exclude_tags,
            strict_quality=strict_quality,
        )
        return batch_results.get(0, [])

    if query_emb is None:
        return []

    pref_set = {t.strip() for t in prefer_tags.split(",") if t.strip()}
    excl_set = {t.strip() for t in exclude_tags.split(",") if t.strip()}
    FORBIDDEN_QF = {"hard_subtitle", "low_quality", "wrong_domain"}

    scored = []
    for clip in clips:
        if not _clip_passes_filters(clip, domain=domain, exclude_tags=exclude_tags,
                                    strict_quality=strict_quality):
            continue

        vt = set(clip.get("visual_tags", []))
        qf = {k for k, v in clip.get("quality", {}).items() if v}
        if strict_quality and (qf & FORBIDDEN_QF):
            continue
        if excl_set & (vt | qf):
            continue

        emb_data = clip.get("embedding")
        if not emb_data:
            continue
        emb = np.array(emb_data)
        sim = float(np.dot(query_emb, emb) /
                   (np.linalg.norm(query_emb) * np.linalg.norm(emb) + 1e-8))

        if pref_set and (pref_set & vt):
            sim += 0.1

        scored.append((sim, clip))

    scored.sort(key=lambda x: -x[0])
    results = []
    seen_clips = set()
    for sim, clip in scored[:top_k * 2]:
        cid = clip.get("clip_id", "")
        if cid in seen_clips:
            continue
        seen_clips.add(cid)
        results.append(_clip_to_result(clip, round(sim, 4)))
        if len(results) >= top_k:
            break

    return results


def slice_batch(library: str = "production", domain: str = "",
                clip_duration: float = 5.0, overlap: float = 0.5) -> dict:
    """Phase 2.3: batch-slice all videos in a library/domain.

    Returns stats dict with parent_videos, clips_created, clips_skipped, failed.
    """
    base_dir = Path(f"assets/{library}/{domain}") if domain else Path(f"assets/{library}")
    if not base_dir.exists():
        logger.error(f"Directory not found: {base_dir}")
        return {"error": f"dir not found: {base_dir}"}

    video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
    videos = []
    for ext in video_exts:
        videos.extend(base_dir.rglob(f"*{ext}"))
        videos.extend(base_dir.rglob(f"*{ext.upper()}"))
    videos = sorted(set(v for v in videos if v.is_file()))

    stats = {"parent_videos": len(videos), "clips_created": 0,
             "clips_skipped": 0, "failed": 0, "videos": []}

    # Phase 2.3.1: load CLIP model once for entire batch
    logger.info("Loading CLIP model for batch...")
    shared_analyzer = AssetVisionAnalyzer()
    shared_analyzer._warm_cache()
    logger.info("CLIP model ready.")

    for vp in videos:
        try:
            clips = analyze_and_index_clips(str(vp), clip_duration=clip_duration,
                                            shared_analyzer=shared_analyzer)
            if clips:
                stats["clips_created"] += len(clips)
                stats["videos"].append({"file": str(vp), "clips": len(clips)})
                logger.info(f"  {vp.name}: {len(clips)} clips")
            else:
                stats["failed"] += 1
        except Exception as e:
            logger.warning(f"  Failed: {vp.name} — {e}")
            stats["failed"] += 1

    logger.info(
        f"slice_batch complete: {stats['parent_videos']} videos, "
        f"{stats['clips_created']} clips created, {stats['failed']} failed"
    )
    return stats


# ═══════════════════════════════════════════════════════════════
# Phase 2.3.2: model load tracking
# ═══════════════════════════════════════════════════════════════

_model_load_count = 0


def get_model_load_count() -> int:
    return _model_load_count


def reset_model_load_count() -> None:
    global _model_load_count
    _model_load_count = 0


def _increment_model_load() -> None:
    global _model_load_count
    _model_load_count += 1


# ═══════════════════════════════════════════════════════════════
# Phase 2.3.2: shared helpers
# ═══════════════════════════════════════════════════════════════

FORBIDDEN_FLAGS = {"wrong_domain", "fitness", "gym", "workout", "train",
                   "training", "muscle", "test"}


def resolve_clip_segment_index_path(
    metadata_root: str | Path | None = None,
    allow_production_fallback: bool = True,
) -> Path | None:
    """Return the resolved path to clip_segment_index.json, or None.

    Single source of truth for index path resolution — used by both
    the search backend and the retrieval plan validator.
    """
    production = Path("assets/index/clip_segment_index.json")

    if metadata_root is not None:
        scoped = Path(metadata_root) / "clip_segment_index.json"
        if scoped.exists():
            return scoped
        if allow_production_fallback:
            return production
        return None

    # metadata_root is None
    if allow_production_fallback:
        return production
    return None


def _load_clip_data_from_file(path: Path) -> list[dict]:
    """Parse a clip_segment_index.json file into a flat list of clip dicts.

    Supports four formats:
      A. Top-level list:       [{"clip_id": "..."}, ...]
      B. Top-level dict clips: {"clips": [{"clip_id": "..."}, ...]}
      C. Top-level dict records (flat): {"records": [{"clip_id": "..."}, ...]}
      D. Top-level dict parents (nested):
           {"parents": [{"parent_video": "...", "clips": [...], "tags": [...]}, ...]}
           Also supports "segments" as child key.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []

    # Format A: top-level list
    if isinstance(data, list):
        return [dict(item) for item in data if isinstance(item, dict)]

    if not isinstance(data, dict):
        return []

    # Format B: top-level "clips"
    top_clips = data.get("clips")
    if isinstance(top_clips, list):
        return [dict(item) for item in top_clips if isinstance(item, dict)]

    # Format C: top-level "records" — flat clips (no nested children)
    records = data.get("records")
    if isinstance(records, list):
        is_parent = any(
            isinstance(r, dict) and (
                isinstance(r.get("clips"), list)
                or isinstance(r.get("segments"), list)
            )
            for r in records
        )
        if not is_parent:
            return [dict(r) for r in records if isinstance(r, dict)]
        parents = records
    else:
        parents = data.get("parents", [])

    if not isinstance(parents, list):
        return []

    # Format D: parents with nested clips/segments
    flattened = []
    for parent in parents:
        if not isinstance(parent, dict):
            continue
        parent_video = parent.get("parent_video", "")
        parent_tags = parent.get("tags", parent.get("visual_tags", []))
        children = parent.get("clips", parent.get("segments", []))
        if not isinstance(children, list):
            continue
        for child in children:
            if not isinstance(child, dict):
                continue
            clip = dict(child)
            if parent_video and not clip.get("parent_video"):
                clip["parent_video"] = parent_video
            if parent_tags and not clip.get("asset_tags"):
                clip["asset_tags"] = parent_tags
            flattened.append(clip)

    return flattened


def _load_clip_segment_index(search_context=None) -> list[dict]:
    """Load clip_segment_index.json using the unified resolver."""
    if search_context is not None:
        meta_root = getattr(search_context, "metadata_root", None)
        allow_fb = getattr(search_context, "allow_production_fallback", True)
        idx_path = resolve_clip_segment_index_path(
            metadata_root=meta_root,
            allow_production_fallback=allow_fb,
        )
    else:
        idx_path = resolve_clip_segment_index_path()

    if idx_path is None or not idx_path.exists():
        return []
    return _load_clip_data_from_file(idx_path)


def _clip_passes_filters(clip: dict, domain: str = "", exclude_tags: str = "",
                         strict_quality: bool = True,
                         hard_subtitle_policy: str = "keep") -> bool:
    """Check if a clip passes domain/quality/exclude filters."""
    parent = clip.get("parent_video", "").replace("\\", "/").lower()

    # Domain filter
    if domain and domain not in parent:
        return False

    # Quality flags
    qf = {k for k, v in clip.get("quality", {}).items() if v}
    if strict_quality and (qf & FORBIDDEN_FLAGS):
        return False
    if hard_subtitle_policy == "reject" and "hard_subtitle" in qf:
        return False

    # Exclude tags
    if exclude_tags:
        excl_set = {t.strip().lower() for t in exclude_tags.split(",") if t.strip()}
        vt = {t.lower() for t in clip.get("visual_tags", [])}
        if excl_set & vt:
            return False

    return True


# ═══════════════════════════════════════════════════════════════
# Phase 2.3.2: batch CLIP search — one model load for N queries
# ═══════════════════════════════════════════════════════════════

def search_clips_batch(queries: list, top_k: int = 10, domain: str = "",
                       prefer_tags: str = "", exclude_tags: str = "",
                       strict_quality: bool = True,
                       hard_subtitle_policy: str = "keep") -> tuple[dict, dict]:
    """Batch CLIP search: one model load, one index load, N queries.

    Args:
        queries: list of (shot_id, query_text, required_tags, forbidden_tags)
        top_k: max results per query.
        domain: e.g. "scenery".
        prefer_tags: comma-separated preferred visual tags.
        exclude_tags: comma-separated excluded visual tags.
        strict_quality: if True, hard-exclude fitness/gym/wrong_domain etc.
        hard_subtitle_policy: "keep" or "reject".

    Returns:
        (results_by_shot_id: dict, stats: dict)
    """
    global _model_load_count
    clips = _load_clip_segment_index()
    stats = {"backend": "CLIP_SLICE_INDEX", "total_clips": len(clips),
             "model_loads": _model_load_count, "error": ""}

    if not clips:
        stats["error"] = "empty_index"
        return {}, stats

    # --- Load CLIP once ---
    try:
        from .indexer import AssetIndexer
        indexer = AssetIndexer()
        indexer._load_model()
        _increment_model_load()
        stats["model_loads"] = _model_load_count
        logger.info("Retrieval session initialized")
    except (MemoryError, OSError, RuntimeError, ImportError) as e:
        stats["error"] = f"CLIP unavailable: {e}"
        logger.warning(f"CLIP model load failed: {e}")
        return {}, stats

    # --- Encode all query texts ---
    query_embs: dict[int, np.ndarray | None] = {}
    for shot_id, query_text, _req, _forbid in queries:
        if query_text:
            try:
                query_embs[shot_id] = indexer.encode_text(query_text)
            except Exception:
                query_embs[shot_id] = None
        else:
            query_embs[shot_id] = None

    # --- Pre-extract clip embeddings as numpy ---
    clip_embs = []
    for clip in clips:
        emb_data = clip.get("embedding")
        if emb_data is not None:
            clip_embs.append(np.array(emb_data))
        else:
            clip_embs.append(None)

    # --- Score each query against all clips ---
    pref_set = {t.strip().lower() for t in prefer_tags.split(",") if t.strip()}
    results: dict[int, list] = {}

    for shot_id, query_text, req_tags, forbid_tags in queries:
        q_emb = query_embs.get(shot_id)
        if q_emb is None:
            results[shot_id] = []
            continue

        forbid_set = {t.strip().lower() for t in (forbid_tags or [])}
        req_set = {t.strip().lower() for t in (req_tags or [])}

        scored = []
        for i, clip in enumerate(clips):
            if not _clip_passes_filters(clip, domain=domain, exclude_tags=exclude_tags,
                                        strict_quality=strict_quality,
                                        hard_subtitle_policy=hard_subtitle_policy):
                continue

            emb = clip_embs[i]
            if emb is None:
                continue

            vt = {t.lower() for t in clip.get("visual_tags", [])}
            if forbid_set & vt:
                continue

            sim = float(np.dot(q_emb, emb) /
                       (np.linalg.norm(q_emb) * np.linalg.norm(emb) + 1e-8))

            # Prefer boost
            if pref_set and (pref_set & vt):
                sim += 0.10

            # Required tags boost
            if req_set & vt:
                sim += 0.05 * len(req_set & vt)

            scored.append((sim, clip))

        scored.sort(key=lambda x: -x[0])

        # Dedup by clip_id
        seen = set()
        deduped = []
        for s, clip in scored:
            cid = clip.get("clip_id", "")
            if cid and cid not in seen:
                seen.add(cid)
                deduped.append(_clip_to_result(clip, round(s, 4)))
            elif not cid:
                deduped.append(_clip_to_result(clip, round(s, 4)))
            if len(deduped) >= top_k:
                break

        results[shot_id] = deduped

    logger.info(f"CLIP model load count: {_model_load_count}")
    stats["clip_queries"] = len(queries)
    stats["clip_results"] = sum(len(v) for v in results.values())
    return results, stats


# ═══════════════════════════════════════════════════════════════
# Phase 2.3.2: METADATA_FALLBACK — no CLIP, use clip_segment_index metadata
# ═══════════════════════════════════════════════════════════════

def search_clips_metadata(queries: list, top_k: int = 10, domain: str = "",
                          prefer_tags: str = "", exclude_tags: str = "",
                          strict_quality: bool = True,
                          hard_subtitle_policy: str = "keep",
                          search_context=None) -> tuple[dict, dict]:
    """Metadata-only fallback search — no CLIP model needed.

    Uses visual_tags, domain, category, shot_type, emotion from
    clip_segment_index.json for keyword/tag-based scoring.

    Args:
        queries: list of (shot_id, query_text, required_tags, forbidden_tags)
        search_context: optional AssetSearchContext for scoped metadata paths

    Returns:
        (results_by_shot_id: dict, stats: dict)
    """
    clips = _load_clip_segment_index(search_context=search_context)
    stats = {
        "backend": "METADATA_FALLBACK",
        "total_clips": len(clips),
        "filtered_domain": 0,
        "filtered_quality": 0,
        "error": "",
    }

    if not clips:
        stats["error"] = "empty_index"
        return {}, stats

    pref_set = {t.strip().lower() for t in prefer_tags.split(",") if t.strip()}

    results: dict[int, list] = {}

    for shot_id, query_text, req_tags, forbid_tags in queries:
        req_set = {t.strip().lower() for t in (req_tags or [])}
        forbid_set = {t.strip().lower() for t in (forbid_tags or [])}

        # Tokenize visual_query for keyword matching
        query_tokens: set[str] = set()
        if query_text:
            import re
            ql = query_text.lower()
            tokens = re.findall(r"[一-鿿]+|[a-zA-Z]+", ql)
            query_tokens = {t for t in tokens if len(t) >= 2}

        scored = []
        for clip in clips:
            if not _clip_passes_filters(clip, domain=domain, exclude_tags=exclude_tags,
                                        strict_quality=strict_quality,
                                        hard_subtitle_policy=hard_subtitle_policy):
                if domain and domain not in clip.get("parent_video", "").replace("\\", "/").lower():
                    stats["filtered_domain"] += 1
                else:
                    stats["filtered_quality"] += 1
                continue

            vt = {t.lower() for t in clip.get("visual_tags", [])}

            # Forbidden tags → exclude
            if forbid_set & vt:
                continue

            # --- Scoring ---
            score = 0.0

            # required_tags: +0.30 each
            if req_set:
                hits = req_set & vt
                score += len(hits) * 0.30

            # visual_query keywords vs visual_tags: +0.15 each
            if query_tokens:
                for token in query_tokens:
                    for tag in vt:
                        if token in tag or tag in token:
                            score += 0.15
                            break

            # domain exact match: +0.25
            clip_domain = clip.get("domain", "")
            if domain and clip_domain.startswith(domain):
                score += 0.25
            elif domain:
                # partial: domain appears in parent path
                parent = clip.get("parent_video", "").replace("\\", "/").lower()
                if domain in parent:
                    score += 0.20

            # category match: +0.15
            category = clip.get("category", "")
            if category and query_text and category in query_text.lower():
                score += 0.15

            # shot_type match: +0.10 (query text may mention shot type)
            shot_type = clip.get("shot_type", "")
            if shot_type and query_text and shot_type in query_text.lower():
                score += 0.10

            # emotion match: +0.05
            emotion = clip.get("emotion", "")
            if emotion and query_text and emotion in query_text.lower():
                score += 0.05

            # prefer_tag bonus
            if pref_set:
                score += len(pref_set & vt) * 0.10

            # Base floor — every clip gets a tiny score if nothing matched
            score = max(score, 0.03)

            scored.append((score, clip))

        scored.sort(key=lambda x: -x[0])

        # Dedup by clip_id
        seen = set()
        deduped = []
        for s, clip in scored:
            cid = clip.get("clip_id", "")
            if cid and cid not in seen:
                seen.add(cid)
                deduped.append(_clip_to_result(clip, round(s, 4)))
            elif not cid:
                deduped.append(_clip_to_result(clip, round(s, 4)))
            if len(deduped) >= top_k:
                break

        results[shot_id] = deduped

    logger.info(
        f"METADATA_FALLBACK: {len(queries)} queries, "
        f"{sum(len(v) for v in results.values())} results, "
        f"domain_filtered={stats['filtered_domain']}, "
        f"quality_filtered={stats['filtered_quality']}"
    )
    stats["clip_queries"] = len(queries)
    stats["clip_results"] = sum(len(v) for v in results.values())
    return results, stats


def _clip_to_result(clip: dict, score: float) -> dict:
    """Convert a clip dict to a unified search result."""
    return {
        "clip_id": clip.get("clip_id", ""),
        "file_path": clip.get("parent_video", ""),
        "start_time": clip.get("start_time", 0),
        "end_time": clip.get("end_time", 0),
        "score": score,
        "visual_tags": clip.get("visual_tags", []),
        "shot_type": clip.get("shot_type", ""),
        "emotion": clip.get("emotion", ""),
        "quality": clip.get("quality", {}),
        "resolution": clip.get("resolution", "?"),
        "retrieval_backend": clip.get("retrieval_backend", "CLIP_SLICE_INDEX"),
    }


def debug_search_clips(query: str, top_k: int = 30, domain: str = "",
                       prefer_tags: str = "", exclude_tags: str = "",
                       strict_quality: bool = True) -> dict:
    """Phase 2.3: diagnostic clip search with detailed per-candidate info."""
    clip_file = Path("assets/index/clip_segment_index.json")
    total_clips = 0
    if clip_file.exists():
        loaded = json.loads(clip_file.read_text("utf-8"))
        if isinstance(loaded, list):
            total_clips = len(loaded)
        elif isinstance(loaded, dict):
            total_clips = len(loaded.get("clips", loaded.get("records", [])))

    results = search_clips(query=query, top_k=top_k, domain=domain,
                           prefer_tags=prefer_tags, exclude_tags=exclude_tags,
                           strict_quality=strict_quality)

    diagnostic = {
        "query": query,
        "domain": domain,
        "total_clips_in_index": total_clips,
        "results_returned": len(results),
        "candidates": [],
    }

    for r in results:
        diagnostic["candidates"].append({
            "clip_id": r.get("clip_id", ""),
            "parent_video": Path(r.get("file_path", "")).name if r.get("file_path") else "?",
            "start": r.get("start_time", 0),
            "end": r.get("end_time", 0),
            "semantic_score": r.get("score", 0),
            "final_score": r.get("score", 0),
            "visual_tags": r.get("visual_tags", []),
            "quality_flags": [k for k, v in r.get("quality", {}).items() if v],
            "reject_reasons": [],
        })

    return diagnostic
