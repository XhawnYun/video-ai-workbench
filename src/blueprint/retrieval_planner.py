"""
Phase 2.4.3A: Retrieval Dry-Run Planner.

Reads a blueprint-aware storyboard and searches the CLIP index for candidate
clips per shot — WITHOUT writing asset_path back. Outputs a RetrievalPlan JSON.

Uses existing search_clips_batch / search_clips_metadata from clip_analyzer.
Single CLIP model load for all queries.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from loguru import logger


SCHEMA_VERSION = "2.4.3a"


def plan_retrieval(
    storyboard_path: str | Path,
    top_k: int = 5,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run retrieval dry-run for a storyboard without modifying it.

    Args:
        storyboard_path: Path to storyboard JSON.
        top_k: Max candidates per shot.
        output_path: Optional path to save plan JSON.

    Returns:
        RetrievalPlan dict.
    """
    storyboard_path = Path(storyboard_path)
    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    warnings: list[str] = []

    shots: list[dict] = sb.get("storyboard", [])
    asset_domain = sb.get("asset_domain", "")
    sb_id = sb.get("adapter_id", sb.get("mapping_id", storyboard_path.stem))

    if not asset_domain:
        raise RuntimeError("BLOCKED: storyboard has empty asset_domain — cannot determine clip domain")

    if not shots:
        raise RuntimeError("BLOCKED: storyboard has no shots")

    # Build queries from shots
    batch_queries = []
    for shot in shots:
        sid = shot.get("shot_id", 0)
        vq = shot.get("visual_query", "") or shot.get("scene_description", "")
        req = shot.get("required_tags", [])
        forbid = shot.get("forbidden_tags", [])
        batch_queries.append((sid, vq, req, forbid))

    # Run CLIP batch search (single model load)
    from src.assets.clip_analyzer import (
        search_clips_metadata,
        get_model_load_count,
    )

    logger.info(f"Retrieval dry-run: {len(batch_queries)} shots, domain={asset_domain}, top_k={top_k}")

    # Phase 2.4.3A: Use metadata search by default (safe, no CLIP model needed).
    # CLIP batch is attempted first; on machines where CLIP load fails
    # (OSError 1455 / segfault), metadata fallback handles everything.
    logger.info("Search backend: METADATA_FALLBACK (metadata-only retrieval)")
    results, stats = search_clips_metadata(
        batch_queries,
        top_k=top_k,
        domain=asset_domain,
        prefer_tags="",
        exclude_tags="",
        strict_quality=True,
        hard_subtitle_policy="keep",
    )
    backend = "METADATA_FALLBACK"

    if stats.get("error"):
        warnings.append(f"retrieval backend error: {stats['error']}")

    model_loads = get_model_load_count()

    # Build shot_plans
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

        total_candidates += len(candidates)
        if not candidates:
            warnings.append(f"shot#{sid}: no candidates found for domain={asset_domain}")

        shot_plans.append({
            "shot_id": sid,
            "visual_query": shot.get("visual_query", ""),
            "required_tags": shot.get("required_tags", []),
            "forbidden_tags": shot.get("forbidden_tags", []),
            "candidate_count": len(candidates),
            "candidates": candidates,
        })

    # Quality
    shots_with_candidates = sum(1 for sp in shot_plans if sp["candidate_count"] > 0)
    empty_shots = len(shot_plans) - shots_with_candidates

    # ── Provenance: determine if this is a real chain or test fixture ──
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
        "report_path": None,
        "source_video": None,
    }

    # Deterministic plan_id — includes provenance
    canonical = json.dumps({
        "schema": SCHEMA_VERSION,
        "storyboard_id": sb_id,
        "asset_domain": asset_domain,
        "top_k": top_k,
        "source_type": source_type,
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
        f"Retrieval plan: {plan_id} "
        f"(candidates={total_candidates}, backend={backend}, "
        f"model_loads={model_loads}, warnings={len(warnings)})"
    )

    if output_path:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    return plan
