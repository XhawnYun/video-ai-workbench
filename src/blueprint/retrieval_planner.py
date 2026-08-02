"""
Phase 2.4.3A.3: Retrieval Dry-Run Planner with Source Exclusion.

Excludes candidates that match the source/reference video by path or SHA1.
Uses a per-run file-hash cache to avoid redundant I/O.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "2.4.3a"
EXCLUSION_POLICY_VERSION = "source_exclusion_v1"


@dataclass(frozen=True)
class AssetSearchContext:
    """Optional search isolation context — restricts asset/metadata lookups.

    When None (default), the search uses production paths as before Phase 2.8B.
    When set, searches are scoped to the provided roots.

    asset_root:
        Only candidates whose parent_video is within this directory are kept.
        Applied AFTER source exclusion, BEFORE top-k trim.

    metadata_root:
        Overrides the clip_segment_index.json path used by METADATA_FALLBACK
        and the retrieval plan validator.  Default: assets/index/

    database_path:
        Reserved for future database-scoped retrieval.  The current retrieval
        backends (CLIP index and metadata fallback) do NOT consume this field.
        It is stored in the job plan for forward compatibility only.

    allow_production_fallback:
        Controls whether the metadata index falls back to the production
        assets/index/clip_segment_index.json when the scoped index is
        missing.  asset_root boundary is ALWAYS enforced regardless of
        this flag — candidates outside asset_root are always dropped.
    """
    asset_root: Path | None = None
    metadata_root: Path | None = None
    database_path: Path | None = None
    allow_production_fallback: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_root": str(self.asset_root) if self.asset_root else None,
            "metadata_root": str(self.metadata_root) if self.metadata_root else None,
            "database_path": str(self.database_path) if self.database_path else None,
            "allow_production_fallback": self.allow_production_fallback,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "AssetSearchContext | None":
        if not d:
            return None
        return cls(
            asset_root=Path(d["asset_root"]) if d.get("asset_root") else None,
            metadata_root=Path(d["metadata_root"]) if d.get("metadata_root") else None,
            database_path=Path(d["database_path"]) if d.get("database_path") else None,
            allow_production_fallback=d.get("allow_production_fallback", True),
        )
import json
from pathlib import Path
from typing import Any

from loguru import logger


def _sha1_cache() -> dict[str, str]:
    """Module-level hash cache: normalized path → SHA1."""
    if not hasattr(_sha1_cache, "_cache"):
        _sha1_cache._cache: dict[str, str] = {}  # type: ignore
    return _sha1_cache._cache  # type: ignore


def _file_sha1(path: str) -> str:
    """Compute SHA1 of a file (cached per normalized path)."""
    cache = _sha1_cache()
    norm = str(Path(path).resolve()).replace("\\", "/")
    if norm in cache:
        return cache[norm]
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        cache[norm] = h.hexdigest()
    except Exception as e:
        logger.error(f"SHA1 failed for {path}: {e}")
        cache[norm] = ""
    return cache[norm]


def _norm_path(p: str) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


def _is_path_within(path_val: str | Path, root_val: str | Path) -> bool:
    """Return True if path_val is inside root_val (prefix-safe).

    Uses Path.relative_to() — rejects sibling-prefix attacks like
    root=\\assets\\safe against file=\\assets\\safe_evil\\clip.mp4.
    """
    try:
        Path(path_val).resolve(strict=False).relative_to(Path(root_val).resolve(strict=False))
        return True
    except (ValueError, OSError):
        return False


def plan_retrieval(
    storyboard_path: str | Path,
    top_k: int = 5,
    output_path: str | Path | None = None,
    *,
    search_context: AssetSearchContext | None = None,
) -> dict[str, Any]:
    storyboard_path = Path(storyboard_path)

    # ── Reject unsupported database_path before any retrieval ──
    if (
        search_context is not None
        and search_context.database_path is not None
    ):
        raise ValueError(
            "AssetSearchContext.database_path is reserved for a future "
            "database retrieval backend and is unsupported by the current "
            "metadata/CLIP retrieval backend"
        )

    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    warnings: list[str] = []

    shots: list[dict] = sb.get("storyboard", [])
    asset_domain = sb.get("asset_domain", "")
    sb_id = sb.get("adapter_id", sb.get("mapping_id", storyboard_path.stem))

    if not asset_domain:
        raise RuntimeError("BLOCKED: storyboard has empty asset_domain")
    if not shots:
        raise RuntimeError("BLOCKED: storyboard has no shots")

    # ── Source video SHA1 ──
    source_video = sb.get("source_video") or None
    source_sha1 = _file_sha1(source_video) if source_video and Path(source_video).exists() else ""
    if source_video and not source_sha1:
        warnings.append(f"source_exclusion: could not compute SHA1 for {source_video}")

    # ── Build queries ──
    retrieval_pool_size = max(top_k * 3, top_k + 10)
    batch_queries = []
    for shot in shots:
        sid = shot.get("shot_id", 0)
        vq = shot.get("visual_query", "") or shot.get("scene_description", "")
        req = shot.get("required_tags", [])
        forbid = shot.get("forbidden_tags", [])
        batch_queries.append((sid, vq, req, forbid))

    # ── Search (request larger pool to compensate for exclusions) ──
    from src.assets.clip_analyzer import (
        search_clips_metadata,
        get_model_load_count,
    )

    logger.info(f"Retrieval dry-run: {len(batch_queries)} shots, domain={asset_domain}, "
                f"top_k={top_k}, pool={retrieval_pool_size}")

    results, stats = search_clips_metadata(
        batch_queries,
        top_k=retrieval_pool_size,
        domain=asset_domain,
        prefer_tags="",
        exclude_tags="",
        strict_quality=True,
        hard_subtitle_policy="keep",
        search_context=search_context,
    )
    backend = "METADATA_FALLBACK"
    if stats.get("error"):
        warnings.append(f"retrieval backend error: {stats['error']}")
    model_loads = get_model_load_count()

    # ── Source exclusion ──
    source_norm = _norm_path(source_video) if source_video else ""
    excluded: list[dict] = []
    excluded_exact = 0
    excluded_sha1 = 0
    excluded_lineage = 0

    def _is_source_leak(fp: str) -> tuple[bool, str]:
        """Check if a candidate file is the source video or an identical copy."""
        fnorm = _norm_path(fp) if fp else ""
        if source_norm and fnorm == source_norm:
            return True, "exact_path"
        if source_sha1:
            try:
                c_sha1 = _file_sha1(fp)
                if c_sha1 and c_sha1 == source_sha1:
                    return True, "same_content_sha1"
            except Exception:
                pass
        return False, ""

    # ── Build shot_plans with exclusion ──
    shot_plans = []
    total_candidates = 0
    for shot in shots:
        sid = shot.get("shot_id", 0)
        candidates_raw = results.get(sid, [])

        candidates = []
        for c in candidates_raw:
            if not isinstance(c, dict):
                continue
            fp = c.get("file_path") or c.get("parent_video") or ""
            if not fp:
                continue

            is_leak, reason = _is_source_leak(fp)
            if is_leak:
                excluded.append({
                    "clip_id": c.get("clip_id", ""),
                    "parent_video": fp,
                    "reason": reason,
                })
                if reason == "exact_path":
                    excluded_exact += 1
                elif reason == "same_content_sha1":
                    excluded_sha1 += 1
                continue

            # ── Asset root scoping (Phase 2.8B) ──
            if search_context is not None and search_context.asset_root is not None:
                inside_root = _is_path_within(fp, search_context.asset_root) if fp else False
                if not inside_root:
                    continue  # asset_root boundary always enforced

            cs = c.get("start_time", 0) or 0
            ce = c.get("end_time", 0) or 0
            dur = round(ce - cs, 2) if ce > cs else 0
            candidates.append({
                "clip_id": c.get("clip_id", ""),
                "parent_video": fp,
                "start_sec": cs,
                "end_sec": ce,
                "duration_sec": dur,
                "score": c.get("score", 0),
                "domain": asset_domain,
                "backend": backend,
                "evidence": [
                    f"visual_tags={c.get('visual_tags', [])[:5]}",
                    f"shot_type={c.get('shot_type', '')}",
                ],
            })

        # Trim to top_k
        candidates = candidates[:top_k]
        total_candidates += len(candidates)

        if not candidates:
            warnings.append(f"shot#{sid}: no candidates found (after source exclusion)")

        shot_plans.append({
            "shot_id": sid,
            "visual_query": shot.get("visual_query", ""),
            "required_tags": shot.get("required_tags", []),
            "forbidden_tags": shot.get("forbidden_tags", []),
            "candidate_count": len(candidates),
            "candidates": candidates,
        })

    if excluded:
        warnings.append(f"source_exclusion: {len(excluded)} candidates excluded "
                       f"(exact_path={excluded_exact}, same_sha1={excluded_sha1})")

    # ── Quality ──
    shots_with_candidates = sum(1 for sp in shot_plans if sp["candidate_count"] > 0)
    empty_shots = len(shot_plans) - shots_with_candidates

    # ── Provenance ──
    is_blueprint_aware = sb.get("blueprint_aware", False)
    has_bp_id = bool(sb.get("source_blueprint_id"))
    has_map_id = bool(sb.get("mapping_id"))
    if is_blueprint_aware and has_bp_id and has_map_id:
        source_type = "real_chain"
    else:
        source_type = "test_fixture"
        if not is_blueprint_aware:
            warnings.append("provenance: storyboard is not blueprint_aware — source_type=test_fixture")
        if not has_bp_id:
            warnings.append("provenance: storyboard missing source_blueprint_id — source_type=test_fixture")
        if not has_map_id:
            warnings.append("provenance: storyboard missing mapping_id — source_type=test_fixture")

    provenance = {
        "source_type": source_type,
        "storyboard_path": str(storyboard_path.resolve()),
        "storyboard_id": sb_id,
        "source_blueprint_id": sb.get("source_blueprint_id") or None,
        "mapping_id": sb.get("mapping_id") or None,
        "report_path": sb.get("source_report_path") or None,
        "source_video": source_video,
    }

    source_exclusion = {
        "enabled": True,
        "policy_version": EXCLUSION_POLICY_VERSION,
        "source_video": source_video,
        "source_sha1": source_sha1,
        "requested_top_k": top_k,
        "retrieval_pool_size": retrieval_pool_size,
        "excluded_candidate_count": len(excluded),
        "excluded_by_reason": {
            "exact_path": excluded_exact,
            "same_content_sha1": excluded_sha1,
            "explicit_lineage": excluded_lineage,
        },
        "excluded_candidates": excluded,
    }

    # ── Deterministic plan_id ──
    canonical = json.dumps({
        "schema": SCHEMA_VERSION,
        "exclusion_policy": EXCLUSION_POLICY_VERSION,
        "storyboard_id": sb_id,
        "asset_domain": asset_domain,
        "top_k": top_k,
        "retrieval_pool_size": retrieval_pool_size,
        "source_type": source_type,
        "source_sha1": source_sha1,
    }, sort_keys=True, separators=(",", ":"))
    plan_id = "rp_" + hashlib.sha1(canonical.encode()).hexdigest()[:12]

    plan = {
        "schema_version": SCHEMA_VERSION,
        "plan_id": plan_id,
        "storyboard_id": sb_id,
        "asset_domain": asset_domain,
        "retrieval_backend": backend,
        "model_loads": model_loads,
        "top_k": top_k,
        "provenance": provenance,
        "source_exclusion": source_exclusion,
        "shot_plans": shot_plans,
        "warnings": warnings,
        "quality": {
            "total_shots": len(shots),
            "shots_with_candidates": shots_with_candidates,
            "empty_shots": empty_shots,
            "total_candidates": total_candidates,
            "avg_candidates_per_shot": round(total_candidates / max(len(shots), 1), 1),
        },
    }

    logger.info(
        f"Retrieval plan: {plan_id} (candidates={total_candidates}, "
        f"excluded={len(excluded)}, backend={backend})"
    )

    if output_path:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    return plan
