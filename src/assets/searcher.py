"""
相似素材搜索 — 支持文本搜图、以图搜图、以图搜视频帧。

使用余弦相似度在 CLIP 嵌入空间中检索最相似的素材。

核心入口：search_similar(query, top_k=20)
"""

import json
import pickle
import os
from pathlib import Path
from typing import Union, Optional

import numpy as np
from loguru import logger

from src.config import get_config
from src.db import get_session
from src.models import Asset
from .indexer import AssetIndexer


def search_similar(
    query: Union[str, Path],
    top_k: int = 20,
    media_type: Optional[str] = None,
    source: Optional[str] = None,
    asset_domain: str = "",
    exclude_domain: str = "",
    prefer_category: str = "",
    library_type: str = "",
    prefer_tag: str = "",
    exclude_tag: str = "",
    strict_quality: bool = False,
    debug: bool = False,
) -> list[dict]:
    """搜索与查询最相似的素材。Phase 1.8: CLIP index primary, keyword fallback.

    When debug=True, returns (results, stats_dict) tuple.
    When strict_quality=True, hard-excludes flagged assets (fitness/gym/etc).
    """

    # Phase 1.8: try CLIP index first
    clip_results = _clip_index_search(
        query=str(query) if not isinstance(query, (str, Path)) or (isinstance(query, Path) and not query.exists()) else str(query),
        top_k=top_k, media_type=media_type or "",
        asset_domain=asset_domain or "", library_type=library_type or "",
        prefer_tag=prefer_tag, exclude_tag=exclude_tag, exclude_domain=exclude_domain,
        strict_quality=strict_quality, debug=debug)
    if debug:
        clip_results, stats = clip_results
    if clip_results:
        logger.info("Search backend: CLIP_INDEX")
        if debug:
            return clip_results, stats
        return clip_results

    # Debug mode: return stats immediately instead of silent fallback
    if debug:
        stats["result_count"] = 0
        stats["search_backend"] = "CLIP_INDEX (no results)"
        return [], stats

    logger.info("Search backend: KEYWORD_FALLBACK")

    # 加载排除规则
    cfg = get_config()
    exclude_dirs = [str(Path(d).resolve()) for d in cfg.assets.get("exclude_dirs", [])]
    exclude_patterns = cfg.assets.get("exclude_patterns", [])
    from fnmatch import fnmatch as glob_match

    indexer = AssetIndexer()

    # 获取查询嵌入向量
    query_embedding = _get_query_embedding(query, indexer)
    if query_embedding is None:
        return []

    # 获取库中所有已索引素材
    session = get_session()
    try:
        q = session.query(Asset).filter(Asset.clip_embedding.isnot(None))
        if media_type:
            q = q.filter(Asset.media_type == media_type)
        if source:
            q = q.filter(Asset.source == source)
        candidates = q.all()
    finally:
        session.close()

    if not candidates:
        # Phase 1.1: CLIP embedding missing, fallback to keyword/DB search
        logger.info("素材库中没有CLIP嵌入，使用关键词 fallback 搜索")
        return _keyword_search(query=str(query), top_k=top_k, media_type=media_type, asset_domain=asset_domain, exclude_domain=exclude_domain, prefer_category=prefer_category, library_type=library_type)

    # 计算余弦相似度并排序
    # Phase 1.3.1: domain prefix for filtering
    domain_prefix = f"/{asset_domain}/" if asset_domain else ""

    scored: list[tuple[float, dict]] = []
    skipped_excluded = 0
    for asset in candidates:
        try:
            # Phase 1.1: 排除 test_photos 等测试素材
            asset_path = Path(asset.file_path)
            asset_path_str = str(asset_path.resolve())
            excluded = False
            for ex_dir in exclude_dirs:
                if asset_path_str.startswith(ex_dir):
                    excluded = True
                    break
            if not excluded and exclude_patterns:
                for pat in exclude_patterns:
                    if glob_match(asset_path.name, pat):
                        excluded = True
                        break
            if excluded:
                skipped_excluded += 1
                continue

            # Phase 1.1: skip if file doesn't exist on disk
            if not Path(asset.file_path).exists():
                skipped_excluded += 1
                continue

            # Phase 1.3.1: domain filter
            if domain_prefix:
                pnorm = asset.file_path.replace("\\", "/")
                if domain_prefix not in pnorm:
                    skipped_excluded += 1
                    continue

            emb = pickle.loads(asset.clip_embedding)
            sim = _cosine_similarity(query_embedding, emb)
            scored.append((sim, {
                "file_path": asset.file_path,
                "score": round(float(sim), 6),
                "media_type": asset.media_type,
                "source": asset.source,
                "duration_sec": asset.duration_sec,
                "resolution": asset.resolution,
                "tags": asset.tags or [],
            }))
        except Exception:
            continue

    if skipped_excluded > 0:
        logger.debug(f"Excluded {skipped_excluded} test/pattern assets from search results")

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_k]]


def search_by_asset(
    asset_id: int,
    top_k: int = 20,
) -> list[dict]:
    """以素材库中已有素材为查询，搜索相似项。

    Args:
        asset_id: 素材库中的素材ID
        top_k: 返回结果数
    Returns:
        同 search_similar()
    """
    session = get_session()
    try:
        asset = session.query(Asset).filter(Asset.id == asset_id).first()
        if asset is None or asset.clip_embedding is None:
            logger.warning(f"素材 id={asset_id} 不可用或无嵌入")
            return []
        file_path = asset.file_path
    finally:
        session.close()

    return search_similar(file_path, top_k=top_k)


def _get_query_embedding(
    query: Union[str, Path], indexer: AssetIndexer
) -> Optional[np.ndarray]:
    """根据查询类型获取嵌入向量：图片/视频/文本。"""
    if isinstance(query, Path):
        query = str(query)

    path = Path(query)
    if path.exists() and path.is_file():
        ext = path.suffix.lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
            return indexer.encode_image(path)
        elif ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            return indexer.encode_video_frame(path, time_sec=-1)

    # 默认文本查询
    return indexer.encode_text(query)


def _is_valid_asset(file_path: str, media_type: str, required_media_type: str | None) -> bool:
    """Phase 1.1: validate asset before returning in search results."""
    import os
    p = Path(file_path)
    # Must exist on disk
    if not p.exists():
        return False
    # Must match required media_type if specified
    if required_media_type and media_type != required_media_type:
        return False
    return True


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """计算两个归一化向量的余弦相似度（已包含归一化保护）。"""
    a = a.flatten()
    b = b.flatten()
    denom = np.linalg.norm(a) * np.linalg.norm(b) + 1e-8
    return float(np.dot(a, b) / denom)


# ═══════════════════════════════════════════════════════════════
# Phase 1.1: keyword fallback search (no CLIP embedding needed)
# ═══════════════════════════════════════════════════════════════

def _keyword_search(
    query: str,
    top_k: int = 20,
    media_type: Optional[str] = None,
    asset_domain: str = "",
    exclude_domain: str = "",
    prefer_category: str = "",
    library_type: str = "",
) -> list[dict]:
    """Fallback keyword search against asset file_path and tags.

    Used when assets have no CLIP embeddings indexed.
    Splits query into tokens and does SQL LIKE matching.
    """
    cfg = get_config()
    exclude_dirs = [str(Path(d).resolve()) for d in cfg.assets.get("exclude_dirs", [])]
    exclude_patterns = cfg.assets.get("exclude_patterns", [])
    from fnmatch import fnmatch as glob_match

    # Split query into tokens for LIKE matching
    import re
    tokens = re.findall(r"[一-鿿]+|[a-zA-Z]+", query)
    if not tokens:
        tokens = [query]

    session = get_session()
    try:
        q = session.query(Asset)
        if media_type:
            q = q.filter(Asset.media_type == media_type)

        # Build LIKE conditions from tokens
        from sqlalchemy import or_
        conditions = []
        for token in tokens:
            if len(token) >= 2:  # skip single-char tokens
                like_pat = f"%{token}%"
                conditions.append(Asset.file_path.like(like_pat))
        if conditions:
            q = q.filter(or_(*conditions))

        candidates = q.limit(top_k * 3).all()

        # Phase 1.1: if LIKE search returned too few results, fill with any same-type assets
        if len(candidates) < top_k:
            q2 = session.query(Asset)
            if media_type:
                q2 = q2.filter(Asset.media_type == media_type)
            existing_ids = {c.id for c in candidates}
            fill_candidates = [c for c in q2.limit(top_k * 2).all() if c.id not in existing_ids]
            candidates.extend(fill_candidates)
    finally:
        session.close()

    results: list[dict] = []
    for asset in candidates:
        asset_path = Path(asset.file_path)
        asset_path_str = str(asset_path.resolve())

        # Phase 1.1: skip non-existent files
        if not asset_path.exists():
            continue

        # Exclude logic
        excluded = False
        for ex_dir in exclude_dirs:
            if asset_path_str.startswith(ex_dir):
                excluded = True
                break
        if not excluded and exclude_patterns:
            for pat in exclude_patterns:
                if glob_match(asset_path.name, pat):
                    excluded = True
                    break
        if excluded:
            continue

        # Phase 1.8.1: block reference/rejected paths from search
        fp_check_kw = asset.file_path.replace("\\", "/").lower()
        if "/reference/" in fp_check_kw or "/rejected/" in fp_check_kw:
            continue
        # Only block /local/ if no /production/ match
        if "/production/" not in fp_check_kw and "/local/" in fp_check_kw:
            continue

        # Phase 1.9: FORBIDDEN_KW — block fitness/gym/scenery/test assets by path/name
        FORBIDDEN_KW = ["fitness", "gym", "workout", "train", "training",
                        "muscle", "body", "scenery", "landscape", "dscf", "example"]
        if any(kw in name_lower or kw in fp_check_kw for kw in FORBIDDEN_KW):
            continue

        # Phase 1.6: prefer category bonus
        cat_bonus = 0.0
        if prefer_category and asset.scene_category:
            pref_cats = [c.strip() for c in prefer_category.split(",")]
            if any(pc in (asset.scene_category or "") for pc in pref_cats):
                cat_bonus = 0.2

        # Score: token match ratio + media_type bonus + resolution bonus
        name_lower = asset_path.stem.lower()
        full_path_lower = asset_path_str.lower()
        token_hits = sum(1 for t in tokens if len(t) >= 2 and t.lower() in full_path_lower)
        score = token_hits / max(len([t for t in tokens if len(t) >= 2]), 1)
        score += cat_bonus
        # Bonus for video with 720p+ resolution
        if asset.media_type == "video" and asset.resolution:
            score = min(score + 0.15, 1.0)
        # Base score floor for same-type fill results
        score = max(score, 0.05)

        results.append({
            "file_path": asset.file_path,
            "score": round(score, 4),
            "media_type": asset.media_type,
            "source": asset.source,
            "duration_sec": asset.duration_sec,
            "resolution": asset.resolution,
            "tags": asset.tags or [],
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_k]


# ═══════════════════════════════════════════════════════════════
# AssetSearcher 类（保留向后兼容）
# ═══════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════
# Phase 1.8: CLIP Index Search + Semantic Tagger
# ═══════════════════════════════════════════════════════════════

def _load_clip_index() -> dict | None:
    """Load the CLIP index from assets/index/clip_index.json."""
    ip = Path("assets/index/clip_index.json")
    if not ip.exists():
        return None
    try:
        return json.loads(ip.read_text("utf-8"))
    except Exception:
        return None


def _clip_index_search(query: str, top_k: int = 10, media_type: str = "",
                       asset_domain: str = "", library_type: str = "",
                       prefer_tag: str = "", exclude_tag: str = "",
                       exclude_domain: str = "", strict_quality: bool = False,
                       debug: bool = False):
    """Phase 1.8: search using CLIP embedding cosine similarity.

    When debug=True, returns (results, stats_dict) tuple.
    When strict_quality=True, hard-excludes assets with quality_flags (fitness/gym/etc).
    """
    # Phase 1.9.4: flags that make an asset ineligible in strict mode
    STRICT_BLOCK_FLAGS = {"fitness", "gym", "workout", "train", "training",
                          "muscle", "wrong_domain", "low_quality"}
    HARD_SUBTITLE_FLAG = "hard_subtitle"  # warn but don't block in strict mode

    index = _load_clip_index()
    stats = {
        "total_records": len(index["records"]) if index else 0,
        "filtered_by_media_type": 0,
        "filtered_by_library_path": 0,
        "filtered_by_library_tag": 0,
        "filtered_by_forbidden_cl": 0,
        "filtered_by_domain": 0,
        "filtered_by_exclude_domain": 0,
        "filtered_by_exclude_tag": 0,
        "filtered_by_strict_quality": 0,
        "clean_candidates": 0,
        "flagged_candidates": 0,
        "returned_flagged": False,
        "prefer_tag_fallback": False,
        "scored_all": 0,
        "deduped": 0,
        "result_count": 0,
    }
    if not index:
        if debug:
            return [], stats
        return []

    # Get query embedding
    indexer = AssetIndexer()
    query_emb = indexer.encode_text(query)
    if query_emb is None:
        if debug:
            return [], stats
        return []

    pref_tags = [t.strip() for t in prefer_tag.split(",") if t.strip()]
    excl_tags = [t.strip() for t in exclude_tag.split(",") if t.strip()]
    excl_dirs = [d.strip() for d in exclude_domain.split(",") if d.strip()]

    FORBIDDEN_CL = ["fitness", "gym", "workout", "train", "training",
                    "muscle", "body", "scenery", "landscape", "dscf", "example"]

    # Phase 1.8.1: soft prefer_tag — only filter if results exist after filter
    scored_all = []
    scored_pref = []

    for rec in index["records"]:
        # Filter by media_type
        if media_type and rec.get("media_type", "") != media_type:
            stats["filtered_by_media_type"] += 1
            continue
        # Phase 1.8.1: block reference/rejected paths
        fp_check = rec.get("asset_path", "").replace("\\", "/").lower()
        if "/reference/" in fp_check or "/rejected/" in fp_check:
            stats["filtered_by_library_path"] += 1
            continue
        # Only block /local/ if there's also no /production/ match
        if "/production/" not in fp_check and "/local/" in fp_check:
            stats["filtered_by_library_path"] += 1
            continue
        # Filter by library_type tag
        if library_type:
            rec_lib = rec.get("library_type", "")
            if rec_lib and rec_lib != "unknown" and rec_lib != library_type:
                stats["filtered_by_library_tag"] += 1
                continue
        # Phase 1.9: FORBIDDEN_CL — block fitness/gym/scenery/test assets by path
        if any(kw in fp_check for kw in FORBIDDEN_CL):
            stats["filtered_by_forbidden_cl"] += 1
            continue
        # Filter by asset_domain
        if asset_domain:
            rp = rec.get("asset_path", "").replace("\\", "/").lower()
            if asset_domain.lower() not in rp:
                stats["filtered_by_domain"] += 1
                continue
        # Exclude domain
        if excl_dirs:
            rp = rec.get("asset_path", "").replace("\\", "/").lower()
            if any(f"/{ed}/" in rp for ed in excl_dirs):
                stats["filtered_by_exclude_domain"] += 1
                continue
        # Tag filters
        tags = rec.get("tags", [])
        tag_str = " ".join(tags).lower()
        prefer_match = True
        if pref_tags and not any(pt.lower() in tag_str for pt in pref_tags):
            prefer_match = False
        if excl_tags and any(et.lower() in tag_str for et in excl_tags):
            stats["filtered_by_exclude_tag"] += 1
            continue

        # Phase 1.9.4: strict quality gate — hard-exclude flagged assets
        qf = set(rec.get("quality_flags", []))
        is_flagged = bool(qf & STRICT_BLOCK_FLAGS)
        if is_flagged:
            stats["flagged_candidates"] += 1
        else:
            stats["clean_candidates"] += 1
        if strict_quality and is_flagged:
            stats["filtered_by_strict_quality"] += 1
            continue

        # Cosine similarity
        emb = np.array(rec["embedding"])
        sim = float(np.dot(query_emb, emb) / (np.linalg.norm(query_emb) * np.linalg.norm(emb) + 1e-8))
        item = {
            "file_path": rec["asset_path"],
            "score": round(sim, 4),
            "media_type": rec.get("media_type", ""),
            "source": "clip_index",
            "duration_sec": rec.get("duration", 0),
            "resolution": rec.get("resolution", ""),
            "tags": tags,
            "frame_time": rec.get("frame_time", 0),
            "asset_category": rec.get("asset_category", ""),
            "asset_tags": tags,
            "visual_tags": rec.get("visual_tags", tags),
            "quality_flags": rec.get("quality_flags", []),
            "search_backend": "CLIP_INDEX",
        }
        scored_all.append((sim, item))
        if prefer_match:
            scored_pref.append((sim, item))

    stats["scored_all"] = len(scored_all)

    # Phase 1.9.5: quality-gated fallback — strict mode only blocks STRICT_BLOCK_FLAGS
    # hard_subtitle is a warning, not a block — allowed in both strict and non-strict
    # PROBLEM_FLAGS defines what counts as "flagged" for prefer_tag fallback purposes
    PROBLEM_FLAGS = {"fitness", "gym", "workout", "training", "muscle",
                     "scenery", "landscape", "low_quality", "wrong_domain"}

    if scored_pref:
        effective = scored_pref
        stats["prefer_tag_matched"] = len(scored_pref)
    else:
        effective = scored_all
        if pref_tags:
            stats["prefer_tag_fallback"] = True
            # Separate fully-clean from flagged within scored_all
            clean = [(s, it) for s, it in scored_all
                     if not (set(it.get("quality_flags", [])) & PROBLEM_FLAGS)]
            flagged = [(s, it) for s, it in scored_all
                       if set(it.get("quality_flags", [])) & PROBLEM_FLAGS]
            if clean:
                effective = clean
                logger.info(
                    f"prefer_tag soft-fallback: prefer_tags={pref_tags} matched 0/{len(scored_all)} "
                    f"— strict fallback to clean candidates: yes, returning {len(clean)} clean "
                    f"(excluded {len(flagged)} flagged)"
                )
            elif strict_quality:
                # Phase 2.1.1: strict mode — prefer_tag matched 0 → return EMPTY
                # Only raw_mix / non-strict allows fallback to all clean
                effective = []
                stats["returned_flagged"] = False
                stats["fallback_allowed"] = False
                stats["strict_required_tag"] = True
                logger.warning(
                    f"prefer_tag strict: prefer_tags={pref_tags} matched 0/{len(scored_all)} "
                    f"— STRICT MODE: returning EMPTY (fallback not allowed). "
                    f"{len(scored_all)} clean candidates rejected."
                )
            else:
                stats["returned_flagged"] = True
                logger.warning(
                    f"prefer_tag soft-fallback: prefer_tags={pref_tags} matched 0/{len(scored_all)} "
                    f"— ALL {len(scored_all)} results have quality flags! "
                    f"Returning flagged as last resort."
                )
                effective = flagged or scored_all

    # When strict_quality filtered everything including hard_subtitle-only assets
    if strict_quality and not effective and len(scored_all) == 0:
        stats["returned_flagged"] = False
        logger.warning(
            f"STRICT MODE: 0 candidates passed strict filter — returning EMPTY"
        )

    effective.sort(key=lambda x: x[0], reverse=True)

    # Phase 1.9: dedup by source video — keep only best frame per file
    seen_paths: set[str] = set()
    deduped: list[dict] = []
    for _, item in effective:
        fp = item["file_path"]
        if fp not in seen_paths:
            seen_paths.add(fp)
            deduped.append(item)
        if len(deduped) >= top_k:
            break
    stats["deduped"] = len(deduped)
    stats["result_count"] = len(deduped)

    # Phase 1.9: warn if exclude_tag filtered ALL results
    if stats["filtered_by_exclude_tag"] > 0 and stats["scored_all"] == 0:
        logger.warning(
            f"exclude_tag={excl_tags} excluded ALL {stats['filtered_by_exclude_tag']} "
            f"remaining candidates — returning empty. Check if exclude_tag is too aggressive."
        )

    if debug:
        return deduped, stats
    return deduped


def _tag_assets(library_type: str = "production", media_type: str = "video") -> dict:
    """Phase 1.8: generate semantic tags for assets using CLIP text queries."""
    PRESET_TAGS = [
        "dialogue", "conflict", "reaction", "stage", "broll",
        "indoor", "outdoor", "fitness", "scenery",
        "close_up", "group", "product",
    ]
    index = _load_clip_index()
    if not index:
        logger.warning("No CLIP index found. Run: python run.py assets index")
        return {"error": "no_index"}

    indexer = AssetIndexer()
    # Encode all preset tags
    tag_embs = {}
    for tag in PRESET_TAGS:
        tag_embs[tag] = indexer.encode_text(tag)

    results = {}
    for rec in index["records"]:
        if media_type and rec.get("media_type") != media_type:
            continue
        if library_type and rec.get("library_type") != library_type:
            continue
        fp = rec["asset_path"]
        emb = np.array(rec["embedding"])
        # Score against each tag
        scores = {}
        for tag, tag_emb in tag_embs.items():
            sim = float(np.dot(emb, tag_emb) / (np.linalg.norm(emb) * np.linalg.norm(tag_emb) + 1e-8))
            scores[tag] = round(sim, 3)
        top_tags = sorted(scores.items(), key=lambda x: -x[1])[:5]
        results[fp] = [t for t, s in top_tags if s > 0.15]

    # Save to sidecar
    tag_file = Path("assets/index/asset_tags.json")
    tag_file.parent.mkdir(parents=True, exist_ok=True)
    tag_file.write_text(json.dumps({"tags": results, "total": len(results)}, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Asset tags saved: {tag_file} ({len(results)} assets)")
    return {"path": str(tag_file), "total": len(results)}


def audit_visual_assets(library_type: str = "production", asset_domain: str = "",
                        apply: bool = False) -> dict:
    """Phase 1.9.3: CLIP-based visual quality audit.

    Scores each video against quality/domain labels and flags issues.
    Returns audit results that can be used to auto-reject wrong_domain assets.
    """
    QUALITY_TAGS = [
        # Domain labels
        "short_drama", "dialogue", "conflict", "reaction", "stage", "broll",
        # Problem labels
        "fitness", "gym", "workout", "training", "muscle",
        "scenery", "landscape", "low_quality", "hard_subtitle",
    ]
    PROBLEM_TAGS = {"fitness", "gym", "workout", "training", "muscle",
                    "scenery", "landscape", "low_quality", "hard_subtitle"}

    index = _load_clip_index()
    if not index:
        logger.warning("No CLIP index found. Run: python run.py assets index")
        return {"error": "no_index", "total": 0}

    indexer = AssetIndexer()
    tag_embs = {}
    for tag in QUALITY_TAGS:
        tag_embs[tag] = indexer.encode_text(tag)

    results = {}
    flagged = []
    for rec in index["records"]:
        fp = rec.get("asset_path", "")
        if library_type and rec.get("library_type", "") not in ("", "unknown", library_type):
            continue
        if asset_domain:
            rp = fp.replace("\\", "/").lower()
            if asset_domain.lower() not in rp:
                continue
        emb = np.array(rec["embedding"])
        scores = {}
        for tag, tag_emb in tag_embs.items():
            sim = float(np.dot(emb, tag_emb) / (np.linalg.norm(emb) * np.linalg.norm(tag_emb) + 1e-8))
            scores[tag] = round(sim, 3)
        top_tags = sorted(scores.items(), key=lambda x: -x[1])[:5]
        visual_tags = [t for t, s in top_tags if s > 0.15]
        quality_flags = [t for t in visual_tags if t in PROBLEM_TAGS]
        results[fp] = {
            "visual_tags": visual_tags,
            "quality_flags": quality_flags,
            "visual_score": round(max(s for _, s in top_tags), 3),
            "top_scores": dict(top_tags),
        }
        if quality_flags:
            flagged.append({"file_path": fp, "quality_flags": quality_flags,
                           "visual_tags": visual_tags, "visual_score": results[fp]["visual_score"]})

    # Save audit result
    audit_file = Path("assets/index/audit_visual.json")
    audit_file.parent.mkdir(parents=True, exist_ok=True)
    audit_data = {"results": results, "flagged": flagged, "total_audited": len(results), "flagged_count": len(flagged)}
    audit_file.write_text(json.dumps(audit_data, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Visual audit saved: {audit_file} ({len(results)} audited, {len(flagged)} flagged)")

    if apply and flagged:
        # Update clip_index.json records with audit info
        for rec in index["records"]:
            fp = rec.get("asset_path", "")
            if fp in results:
                rec["visual_tags"] = results[fp]["visual_tags"]
                rec["quality_flags"] = results[fp]["quality_flags"]
                rec["visual_score"] = results[fp]["visual_score"]
        ip = Path("assets/index/clip_index.json")
        ip.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(f"Applied audit to clip_index.json: {len(flagged)} flagged records updated")

    return audit_data


class AssetSearcher:
    """素材相似度搜索引擎（推荐直接使用 search_similar() 函数）。"""

    def __init__(self):
        cfg = get_config()
        self.top_k = cfg.assets.top_k
        self._indexer: Optional[AssetIndexer] = None

    def _get_indexer(self) -> AssetIndexer:
        if self._indexer is None:
            self._indexer = AssetIndexer()
        return self._indexer

    def search(
        self,
        query: Union[str, Path],
        top_k: int = 0,
        media_type: Optional[str] = None,
        source: Optional[str] = None,
        asset_domain: str = "",
        exclude_domain: str = "",
        prefer_category: str = "",
        library_type: str = "",
        strict_quality: bool = False,
    ) -> list[dict]:
        """搜索最相似的素材（委托给 search_similar）。"""
        k = top_k if top_k > 0 else self.top_k
        return search_similar(query, top_k=k, media_type=media_type, source=source,
                              asset_domain=asset_domain, exclude_domain=exclude_domain,
                              prefer_category=prefer_category, library_type=library_type,
                              strict_quality=strict_quality)

    def search_by_asset_id(self, asset_id: int, top_k: int = 0) -> list[dict]:
        """以素材库已有素材为查询找相似项。"""
        k = top_k if top_k > 0 else self.top_k
        return search_by_asset(asset_id, top_k=k)

    def _get_query_embedding(self, query: Union[str, Path]) -> Optional[np.ndarray]:
        return _get_query_embedding(query, self._get_indexer())


# ═══════════════════════════════════════════════════════════════
# 命令行测试入口
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    import argparse

    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    parser = argparse.ArgumentParser(description="相似素材搜索")
    parser.add_argument("query", nargs="?", default=None,
                        help="搜索文本 或 图片/视频路径")
    parser.add_argument("--top-k", "-k", type=int, default=20,
                        help="返回结果数 (默认: 20)")
    parser.add_argument("--type", "-t", choices=["video", "image"], default=None,
                        help="限定素材类型")
    parser.add_argument("--source", "-s", default=None,
                        help="限定来源 (local/crawler/manual)")
    parser.add_argument("--by-id", type=int, default=None,
                        help="以素材ID为查询")
    args = parser.parse_args()

    if args.by_id:
        results = search_by_asset(args.by_id, top_k=args.top_k)
    elif args.query:
        results = search_similar(
            args.query, top_k=args.top_k,
            media_type=args.type, source=args.source,
        )
    else:
        parser.print_help()
        sys.exit(1)

    if not results:
        print("未找到相似素材。")
    else:
        print(f"\n找到 {len(results)} 个结果:\n")
        for i, r in enumerate(results):
            score_pct = r["score"] * 100
            tags_str = ", ".join(r.get("tags", [])[:5])
            print(
                f"[{i+1:2d}] 相似度 {score_pct:5.1f}% | "
                f"{r['media_type']:5s} | {r['resolution'] or '?'}"
            )
            print(f"     {Path(r['file_path']).name}")
            if tags_str:
                print(f"     标签: {tags_str}")
            print()
