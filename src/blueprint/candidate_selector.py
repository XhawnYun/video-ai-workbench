"""
Phase 2.4.3B.1.1: Global Candidate Selector with proper search budget.

MAX_SEARCH_NODES: total node-visit budget (not recursion depth).
MAX_RECURSION_DEPTH: hard recursion limit.
Adjacent-parent check uses original Storyboard time order.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from loguru import logger

from src.rewriter.asset_query import _canonical_segment_key, _has_overlap

BINDING_SCHEMA = "2.4.3b"
ALGORITHM_VERSION = "backtracking_diversity_v2"
MAX_SEARCH_NODES = 200000
MAX_RECURSION_DEPTH = 50
MAX_CANDIDATES_PER_SHOT = 10  # pre-filter to top-N per shot for search feasibility
OVERLAP_THRESHOLD = 0.60
DURATION_TOLERANCE = 0.05


def _norm_path(p: str) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


SHOT_TYPE_BONUS_MAP = {
    "wide": {"wide", "aerial", "establishing"},
    "medium": {"medium", "tracking"},
    "close_up": {"close_up", "detail"},
    "detail": {"detail", "close_up"},
}

EMOTION_MAP = {
    "peaceful": "peaceful", "energetic": "energetic", "excitement": "energetic",
    "warm": "warm", "neutral": "neutral", "confidence": "warm",
    "curiosity": "peaceful", "enthusiasm": "energetic",
}

REQUIRED_TAG_BONUS = 0.08
SHOT_TYPE_BONUS = 0.06
EMOTION_BONUS = 0.04
DURATION_FIT_BONUS = 0.03
PARENT_REUSE_PENALTY = 0.25
ADJACENT_PARENT_PENALTY = 0.35


def _score_candidate(
    candidate: dict, shot: dict,
    parent_use_count: dict[str, int],
    max_parent_uses: int,
) -> tuple[float, dict, bool]:
    fp = candidate.get("parent_video", "")
    fnorm = _norm_path(fp) if fp else ""
    base = candidate.get("score", 0)
    cdur = candidate.get("duration_sec", 0)
    shot_dur = shot.get("duration_sec", 0)
    dur_ok = (cdur + DURATION_TOLERANCE >= shot_dur)
    if not dur_ok:
        return 0.0, {"base_score": base, "duration_filtered": True}, False

    pcount = parent_use_count.get(fnorm, 0)
    if pcount >= max_parent_uses:
        return 0.0, {"base_score": base, "parent_limit": True}, False

    st_bonus = 0.0
    c_shot_type = candidate.get("shot_type", "")
    s_shot_type = shot.get("shot_type", "")
    if c_shot_type and s_shot_type:
        if c_shot_type in SHOT_TYPE_BONUS_MAP.get(s_shot_type, set()):
            st_bonus = SHOT_TYPE_BONUS

    emo_bonus = 0.0
    c_emotion = candidate.get("emotion_target", "")
    s_emotion = shot.get("emotion_target", "")
    if c_emotion and s_emotion:
        if EMOTION_MAP.get(c_emotion, "neutral") == EMOTION_MAP.get(s_emotion, "neutral"):
            emo_bonus = EMOTION_BONUS

    tag_bonus = 0.0
    req_tags = {str(t).lower() for t in shot.get("required_tags", [])}
    c_tags_raw = candidate.get("visual_tags", [])
    if isinstance(c_tags_raw, list):
        c_tags = {str(t).lower() for t in c_tags_raw}
        hits = req_tags & c_tags
        tag_bonus = len(hits) * REQUIRED_TAG_BONUS

    dur_fit = DURATION_FIT_BONUS if cdur >= shot_dur else 0.0
    parent_pen = PARENT_REUSE_PENALTY if pcount >= 1 else 0.0
    total = base + tag_bonus + st_bonus + emo_bonus + dur_fit - parent_pen

    return round(max(0.01, total), 4), {
        "base_score": round(base, 4),
        "required_tag_bonus": round(tag_bonus, 4),
        "shot_type_bonus": round(st_bonus, 4),
        "emotion_bonus": round(emo_bonus, 4),
        "duration_fit_bonus": round(dur_fit, 4),
        "parent_reuse_penalty": round(parent_pen, 4),
        "adjacent_parent_penalty": 0.0,  # checked post-assignment
        "total": round(max(0.01, total), 4),
    }, True


def _check_adjacent_parent_conflict(assignment: list[tuple[int, dict, dict, float]],
                                     shots: list[dict]) -> bool:
    """Check if any two adjacent shots (in original time order) share the same parent."""
    assign_map = {si: c for si, c, sd, t in assignment}
    for i in range(len(shots) - 1):
        si_curr = i
        si_next = i + 1
        if si_curr in assign_map and si_next in assign_map:
            fp_c = assign_map[si_curr].get("parent_video", "")
            fp_n = assign_map[si_next].get("parent_video", "")
            if fp_c and fp_n and _norm_path(fp_c) == _norm_path(fp_n):
                return True
    return False


def _solve_assignment(
    shots: list[dict],
    candidate_pool: dict[int, list[dict]],
    max_parent_uses: int,
) -> tuple[list[tuple[int, dict, dict, float]] | None, dict]:
    """Backtracking with proper search budget.

    Returns (assignment_or_None, diagnostics_dict).
    """
    shot_indices = list(range(len(shots)))
    best: list[tuple] | None = None
    best_total = float("-inf")
    nodes = 0
    backtracks = 0
    max_depth = 0
    budget_exhausted = False
    complete_found = False

    feasible_counts = [
        len([c for c in candidate_pool.get(i, []) if c.get("_feasible", True)])
        for i in shot_indices
    ]
    ordered = sorted(shot_indices, key=lambda i: feasible_counts[i])

    used_segment_keys: set[str] = set()
    used_segments: list[tuple[str, float, float]] = []
    parent_use_count: dict[str, int] = {}

    for i in shot_indices:
        for c in candidate_pool.get(i, []):
            cdur = c.get("duration_sec", 0)
            shot_dur = shots[i].get("duration_sec", 0)
            c["_feasible"] = (cdur + DURATION_TOLERANCE >= shot_dur)

    def _backtrack(pos: int, current: list, total_score: float, depth: int):
        nonlocal best, best_total, nodes, backtracks, max_depth, budget_exhausted, complete_found
        nodes += 1
        if depth > max_depth:
            max_depth = depth
        if nodes > MAX_SEARCH_NODES:
            budget_exhausted = True
            return
        if depth > MAX_RECURSION_DEPTH:
            return

        if pos == len(ordered):
            # Check adjacent-parent constraint in original time order
            if not _check_adjacent_parent_conflict(current, shots):
                if total_score > best_total:
                    best = list(current)
                    best_total = total_score
                    complete_found = True
            else:
                backtracks += 1
            return

        si = ordered[pos]
        shot = shots[si]
        candidates = candidate_pool.get(si, [])

        scored = []
        for c_idx, c in enumerate(candidates):
            if not c.get("_feasible", True):
                continue
            fp = c.get("parent_video", "")
            fnorm = _norm_path(fp) if fp else ""
            cs = c.get("start_sec", 0)
            ce = c.get("end_sec", 0)

            pcount = parent_use_count.get(fnorm, 0)
            if pcount >= max_parent_uses:
                continue

            seg_key = _canonical_segment_key(fnorm, cs, ce) if cs < ce else ""
            if seg_key and seg_key in used_segment_keys:
                continue
            if seg_key and _has_overlap(fnorm, cs, ce, used_segments, OVERLAP_THRESHOLD):
                continue

            total, sd, _ = _score_candidate(c, shot, parent_use_count, max_parent_uses)
            scored.append((total, sd, c_idx, c, fnorm, seg_key))

        scored.sort(key=lambda x: -x[0])

        found_any = False
        for total, sd, c_idx, c, fnorm, seg_key in scored:
            found_any = True
            current.append((si, c, sd, total))
            if seg_key:
                used_segment_keys.add(seg_key)
                used_segments.append((fnorm, cs, ce))
            parent_use_count[fnorm] = parent_use_count.get(fnorm, 0) + 1

            _backtrack(pos + 1, current, total_score + total, depth + 1)

            current.pop()
            if seg_key:
                used_segment_keys.discard(seg_key)
                used_segments.pop()
            parent_use_count[fnorm] = parent_use_count.get(fnorm, 0) - 1
            if parent_use_count.get(fnorm, 0) <= 0:
                parent_use_count.pop(fnorm, None)

        if not found_any:
            backtracks += 1

    _backtrack(0, [], 0.0, 0)

    diagnostics = {
        "algorithm": ALGORITHM_VERSION,
        "max_search_nodes": MAX_SEARCH_NODES,
        "nodes_explored": nodes,
        "backtrack_count": backtracks,
        "max_recursion_depth_reached": max_depth,
        "budget_exhausted": budget_exhausted,
        "complete_solution_found": complete_found,
        "best_total_score": round(best_total, 4) if best else None,
    }

    logger.info(
        f"Search: nodes={nodes}, backtracks={backtracks}, "
        f"max_depth={max_depth}, complete={complete_found}, "
        f"budget_exhausted={budget_exhausted}"
    )
    return best, diagnostics


# ═══════════════════════════════════════════════════════════════
# Main entry
# ═══════════════════════════════════════════════════════════════

def bind_assets(
    storyboard_path: str | Path,
    retrieval_plan_path: str | Path,
    strict: bool = True,
    max_parent_uses: int = 1,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    storyboard_path = Path(storyboard_path)
    plan_path = Path(retrieval_plan_path)

    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    warnings: list[str] = []

    shots: list[dict] = sb.get("storyboard", [])
    shot_plans = plan.get("shot_plans", [])
    sb_id = sb.get("adapter_id", sb.get("mapping_id", storyboard_path.stem))
    plan_id = plan.get("plan_id", "")
    asset_domain = sb.get("asset_domain", "")

    plan_by_shot: dict[int, dict] = {}
    for sp in shot_plans:
        plan_by_shot[int(sp.get("shot_id", 0))] = sp

    se = plan.get("source_exclusion", {})
    source_sha1 = se.get("source_sha1", "")
    source_video = se.get("source_video", "")
    source_norm = _norm_path(source_video) if source_video else ""
    excluded_clip_ids = {ec.get("clip_id", "") for ec in se.get("excluded_candidates", [])}

    # ── Feasibility audit ──
    candidate_pool: dict[int, list[dict]] = {}
    total_feasible = 0
    audit_lines = []
    for si, shot in enumerate(shots):
        sid = shot.get("shot_id", si + 1)
        sp = plan_by_shot.get(sid, {})
        shot_dur = shot.get("duration_sec", 0)
        feasible = []
        for c in sp.get("candidates", []):
            cid = c.get("clip_id", "")
            fp = c.get("parent_video", "")
            fnorm = _norm_path(fp) if fp else ""
            if cid in excluded_clip_ids:
                continue
            if source_norm and fnorm == source_norm:
                continue
            enriched = dict(c)
            enriched["_fnorm"] = fnorm
            enriched["_dur_ok"] = (c.get("duration_sec", 0) + DURATION_TOLERANCE >= shot_dur)
            enriched["_feasible"] = enriched["_dur_ok"]
            feasible.append(enriched)
        # Cap to top-N candidates per shot for search feasibility
        feasible.sort(key=lambda c: c.get("score", 0), reverse=True)
        feasible = feasible[:MAX_CANDIDATES_PER_SHOT]
        candidate_pool[si] = feasible
        dur_ok_count = sum(1 for c in feasible if c["_dur_ok"])
        total_feasible += dur_ok_count
        audit_lines.append(
            f"  shot#{sid}: {len(feasible)} candidates, "
            f"{dur_ok_count} duration-ok, dur_needed={shot_dur:.1f}s"
        )

    unique_parents_pool = len(set(
        c["_fnorm"] for fl in candidate_pool.values() for c in fl if c["_dur_ok"] and c["_fnorm"]
    ))
    audit_lines.append(f"  unique parents (dur-ok pool): {unique_parents_pool}")
    audit_lines.append(f"  total duration-ok: {total_feasible}")
    logger.info("Feasibility audit:\n" + "\n".join(audit_lines))

    # ── Global assignment ──
    assignment = None
    diagnostics = {
        "algorithm": ALGORITHM_VERSION,
        "max_search_nodes": MAX_SEARCH_NODES,
        "nodes_explored": 0,
        "backtrack_count": 0,
        "max_recursion_depth_reached": 0,
        "budget_exhausted": False,
        "complete_solution_found": False,
    }

    if total_feasible >= len(shots):
        assignment, diagnostics = _solve_assignment(shots, candidate_pool, max_parent_uses)
    else:
        warnings.append(f"infeasible: only {total_feasible} duration-ok candidates for {len(shots)} shots")

    if diagnostics.get("budget_exhausted") and not diagnostics.get("complete_solution_found"):
        raise RuntimeError(
            f"BLOCKED: search budget exhausted ({MAX_SEARCH_NODES} nodes) "
            f"without finding complete assignment for {len(shots)} shots"
        )

    if assignment is None and strict:
        reason = "budget_exhausted" if diagnostics.get("budget_exhausted") else "no_feasible_assignment"
        raise RuntimeError(
            f"BLOCKED: no feasible global assignment ({reason}). "
            f"duration-ok pool={total_feasible}, unique_parents={unique_parents_pool}"
        )

    # ── Build bound storyboard ──
    assign_map: dict[int, tuple] = {}
    if assignment:
        for si, c, sd, total in assignment:
            assign_map[si] = (c, sd, total)

    bound_shots: list[dict] = []
    total_bound = 0
    used_parents_set: set[str] = set()
    used_seg_keys_set: set[str] = set()

    for si, shot in enumerate(shots):
        sid = shot.get("shot_id", si + 1)
        new_shot = dict(shot)
        shot_dur = shot.get("duration_sec", 0)

        if si in assign_map:
            c, sd, total_score = assign_map[si]
            fp = c.get("parent_video", "")
            fnorm = c.get("_fnorm", _norm_path(fp))
            cs = c.get("start_sec", 0)
            ce = c.get("end_sec", 0)
            cdur = c.get("duration_sec", 0)

            if cdur >= shot_dur - DURATION_TOLERANCE:
                offset = (cdur - shot_dur) / 2.0
                asset_start = round(cs + offset, 2)
                asset_end = round(asset_start + shot_dur, 2)
                if asset_end > ce + 0.05:
                    asset_end = ce
                    asset_start = round(ce - shot_dur, 2)
                if asset_start < cs - 0.05:
                    asset_start = cs
                    asset_end = round(cs + shot_dur, 2)
            else:
                asset_start = cs
                asset_end = ce

            new_shot["asset_path"] = fp
            new_shot["asset_start_sec"] = asset_start
            new_shot["asset_end_sec"] = asset_end
            new_shot["clip_id"] = c.get("clip_id", "")
            new_shot["retrieval_backend"] = c.get("backend", plan.get("retrieval_backend", ""))
            new_shot["asset_domain"] = asset_domain
            new_shot["asset_score"] = total_score
            new_shot["asset_duration_sec"] = cdur
            new_shot["selection_score"] = sd
            new_shot["binding_evidence"] = [
                f"total_score={total_score:.4f}",
                f"clip_id={c.get('clip_id','')}",
                f"duration={cdur:.1f}s",
            ]
            new_shot["binding_confidence"] = min(1.0, 0.5 + total_score)
            new_shot["binding_status"] = "bound"
            new_shot["unbound_reason"] = None
            new_shot["asset_media_type"] = "video"
            new_shot["asset_muted"] = shot.get("asset_muted", True)
            new_shot["asset_fallback"] = ""
            new_shot["asset_reason"] = f"bound from retrieval plan {plan_id}"
            new_shot["asset_category"] = ""
            new_shot["keywords_for_asset_search"] = shot.get("required_tags", [])

            seg_key = _canonical_segment_key(fnorm, cs, ce) if cs < ce else ""
            used_seg_keys_set.add(seg_key)
            used_parents_set.add(fnorm)
            total_bound += 1
        else:
            new_shot["asset_path"] = None
            new_shot["asset_start_sec"] = None
            new_shot["asset_end_sec"] = None
            new_shot["clip_id"] = None
            new_shot["retrieval_backend"] = None
            new_shot["asset_score"] = None
            new_shot["selection_score"] = None
            new_shot["binding_status"] = "unbound"
            new_shot["unbound_reason"] = "no_duration_compatible_candidate"
            new_shot["binding_confidence"] = 0.0

        bound_shots.append(new_shot)

    canonical = json.dumps({
        "schema": BINDING_SCHEMA,
        "algorithm": ALGORITHM_VERSION,
        "storyboard_id": sb_id,
        "plan_id": plan_id,
        "strict": strict,
        "max_parent_uses": max_parent_uses,
        "overlap_threshold": OVERLAP_THRESHOLD,
    }, sort_keys=True, separators=(",", ":"))
    binding_id = "bnd_" + hashlib.sha1(canonical.encode()).hexdigest()[:12]

    storyboard = {
        **{k: v for k, v in sb.items() if k != "storyboard"},
        "binding_schema_version": BINDING_SCHEMA,
        "binding_id": binding_id,
        "source_storyboard_id": sb_id,
        "retrieval_plan_id": plan_id,
        "binding_policy": {
            "strict": strict,
            "max_parent_uses": max_parent_uses,
            "algorithm": ALGORITHM_VERSION,
            "max_search_nodes": MAX_SEARCH_NODES,
            "overlap_threshold": OVERLAP_THRESHOLD,
            "duration_tolerance": DURATION_TOLERANCE,
            "bonuses": {
                "required_tag": REQUIRED_TAG_BONUS,
                "shot_type": SHOT_TYPE_BONUS,
                "emotion": EMOTION_BONUS,
                "duration_fit": DURATION_FIT_BONUS,
            },
            "penalties": {
                "parent_reuse": PARENT_REUSE_PENALTY,
                "adjacent_parent": ADJACENT_PARENT_PENALTY,
            },
        },
        "search_diagnostics": diagnostics,
        "binding_summary": {
            "total_shots": len(shots),
            "bound_shots": total_bound,
            "unbound_shots": len(shots) - total_bound,
            "unique_parents": len(used_parents_set),
            "unique_segments": len(used_seg_keys_set),
        },
        "binding_warnings": warnings,
        "storyboard": bound_shots,
    }

    logger.info(f"Binding: {binding_id} (bound={total_bound}/{len(shots)})")

    if output_path:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8")

    return storyboard
