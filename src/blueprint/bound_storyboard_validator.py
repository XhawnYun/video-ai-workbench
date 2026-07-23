"""
Phase 2.4.3B.1: Bound Storyboard Validator (unconditional checks).

For bound shots: duration, range, file existence, source exclusion, dedup, overlap.
For unbound shots: must not leak asset_path/clip_id.
Overlap threshold: >= 0.60 (exactly 0.60 fails).
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from src.rewriter.asset_query import _canonical_segment_key, _has_overlap


def _sha1_cache() -> dict[str, str]:
    if not hasattr(_sha1_cache, "_cache"):
        _sha1_cache._cache: dict[str, str] = {}
    return _sha1_cache._cache


def _file_sha1(path: str) -> str:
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
    except Exception:
        cache[norm] = ""
    return cache[norm]


def _norm_path(p: str) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


def validate_bound_storyboard(
    bound: dict[str, Any],
    source_storyboard: dict[str, Any] | None = None,
    retrieval_plan: dict[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    errors: list[str] = []

    _check_field(errors, bound, "binding_id", str, "")
    _check_field(errors, bound, "binding_schema_version", str, "")
    if bound.get("binding_schema_version") != "2.4.3b":
        errors.append("binding_schema_version: expected '2.4.3b'")

    shots: list = bound.get("storyboard", [])
    if not isinstance(shots, list) or not shots:
        errors.append("storyboard: must be non-empty list")
        return False, errors

    is_strict = bound.get("binding_policy", {}).get("strict", True)

    # ── Cross-validate shot count ──
    if source_storyboard:
        sb_shots = source_storyboard.get("storyboard", [])
        if len(shots) != len(sb_shots):
            errors.append(f"shot count mismatch: bound={len(shots)} source={len(sb_shots)}")

    # ── Source exclusion ──
    source_sha1 = ""
    source_norm = ""
    if retrieval_plan:
        se = retrieval_plan.get("source_exclusion", {})
        source_sha1 = se.get("source_sha1", "")
        sv = se.get("source_video", "")
        source_norm = _norm_path(sv) if sv else ""

    # ── Plan candidate lookup ──
    plan_by_shot: dict[int, dict] = {}
    if retrieval_plan:
        for sp in retrieval_plan.get("shot_plans", []):
            plan_by_shot[int(sp.get("shot_id", 0))] = sp

    # ── Validate shots ──
    used_segment_keys: set[str] = set()
    used_segments: list[tuple[str, float, float]] = []
    prev_parent = ""

    for i, shot in enumerate(shots):
        pfx = f"storyboard[{i}]."
        sid = shot.get("shot_id", i + 1)
        status = shot.get("binding_status", "unbound")
        ap = shot.get("asset_path")
        cid = shot.get("clip_id")
        cs = shot.get("asset_start_sec") or 0
        ce = shot.get("asset_end_sec") or 0
        shot_dur = shot.get("duration_sec", 0)

        # ── Time unchanged from source ──
        if source_storyboard:
            src_shots = source_storyboard.get("storyboard", [])
            if i < len(src_shots):
                ss = src_shots[i]
                for tf in ("start_sec", "end_sec", "duration_sec"):
                    sv_ = ss.get(tf, 0)
                    bv = shot.get(tf, 0)
                    if abs(float(sv_ or 0) - float(bv or 0)) > 0.05:
                        errors.append(f"{pfx}{tf}: changed from {sv_} to {bv}")

        # ── Bound shot checks (unconditional) ──
        if status == "bound":
            # Must have asset_path and clip_id
            if not ap:
                errors.append(f"{pfx}binding_status=bound but asset_path is empty")
            if not cid:
                errors.append(f"{pfx}binding_status=bound but clip_id is empty")

            if ap:
                # File exists
                if not Path(ap).exists():
                    errors.append(f"{pfx}asset_path: file not found: {ap}")

                # Source leak
                fnorm = _norm_path(ap)
                if source_norm and fnorm == source_norm:
                    errors.append(f"{pfx}source video leak: {ap}")
                if source_sha1 and Path(ap).exists():
                    c_sha1 = _file_sha1(ap)
                    if c_sha1 and c_sha1 == source_sha1:
                        errors.append(f"{pfx}same_content_sha1 leak: {ap}")

                # Duration: must be exact
                actual_dur = ce - cs if isinstance(cs, (int, float)) and isinstance(ce, (int, float)) else 0
                if isinstance(shot_dur, (int, float)):
                    if actual_dur < shot_dur - 0.06:
                        errors.append(
                            f"{pfx}bound shot duration ({actual_dur:.2f}s) < shot ({shot_dur:.2f}s)")
                    if abs(actual_dur - shot_dur) > 0.05:
                        errors.append(
                            f"{pfx}bound shot duration mismatch: "
                            f"asset=({cs:.2f}-{ce:.2f}={actual_dur:.2f}s) shot={shot_dur:.2f}s")

                # Time validity
                if isinstance(cs, (int, float)) and isinstance(ce, (int, float)):
                    if ce <= cs:
                        errors.append(f"{pfx}asset_end={ce} <= asset_start={cs}")

                # Within candidate range
                if retrieval_plan and sid in plan_by_shot:
                    sp = plan_by_shot[sid]
                    found = False
                    for c in sp.get("candidates", []):
                        if c.get("clip_id") == cid:
                            found = True
                            cstart = c.get("start_sec", 0)
                            cend = c.get("end_sec", 0)
                            if cs < cstart - 0.06:
                                errors.append(f"{pfx}asset_start={cs} < candidate.start={cstart}")
                            if ce > cend + 0.06:
                                errors.append(f"{pfx}asset_end={ce} > candidate.end={cend}")
                            break
                    if not found:
                        errors.append(f"{pfx}clip_id='{cid}' not in retrieval plan candidates")

                # Segment dedup (on original candidate range, not adapted)
                seg_key = _canonical_segment_key(fnorm, cs, ce) if cs < ce else ""
                if seg_key:
                    if seg_key in used_segment_keys:
                        errors.append(f"{pfx}duplicate physical segment: {seg_key}")
                    used_segment_keys.add(seg_key)
                    used_segments.append((fnorm, cs, ce))

                # Overlap check: >= 0.60 fails
                if _has_overlap(fnorm, cs, ce, used_segments[:-1], threshold=0.6):
                    errors.append(f"{pfx}overlap conflict (ratio >= 0.60)")

                # Adjacent parent
                if prev_parent and fnorm == prev_parent:
                    errors.append(f"{pfx}adjacent parent repeat: {Path(ap).name}")

                prev_parent = fnorm

                # selection_score exists
                if not shot.get("selection_score"):
                    errors.append(f"{pfx}bound shot missing selection_score")

            # NaN checks
            for f in ("asset_start_sec", "asset_end_sec", "asset_score"):
                v = shot.get(f)
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    errors.append(f"{pfx}{f}: NaN/Inf not allowed")

        # ── Unbound shot checks ──
        elif status == "unbound":
            if ap:
                errors.append(f"{pfx}binding_status=unbound but asset_path is set")
            if cid:
                errors.append(f"{pfx}binding_status=unbound but clip_id is set")
            if shot.get("asset_start_sec") is not None:
                errors.append(f"{pfx}binding_status=unbound but asset_start_sec is set")
            if shot.get("asset_end_sec") is not None:
                errors.append(f"{pfx}binding_status=unbound but asset_end_sec is set")

        # ── Unknown status ──
        else:
            errors.append(f"{pfx}binding_status: must be 'bound' or 'unbound', got '{status}'")

    # ── Strict mode: no unbound shots ──
    unbound_count = sum(1 for s in shots if s.get("binding_status") == "unbound")
    if is_strict and unbound_count > 0:
        errors.append(f"strict mode: {unbound_count} unbound shots not allowed")

    return len(errors) == 0, errors


def _check_field(errors, data, key, expected_type, prefix):
    val = data.get(key)
    if not isinstance(val, expected_type):
        errors.append(f"{prefix}{key}: expected {_tn(expected_type)}, got {type(val).__name__}")


def _tn(t):
    if isinstance(t, tuple):
        return " | ".join(x.__name__ for x in t)
    return t.__name__


def validate_bound_file(
    bound_path: str | Path,
    storyboard_path: str | Path | None = None,
    plan_path: str | Path | None = None,
) -> tuple[bool, list[str]]:
    bp = Path(bound_path)
    if not bp.exists():
        return False, [f"File not found: {bp}"]
    data = json.loads(bp.read_text(encoding="utf-8"))
    sb = None
    if storyboard_path:
        sp = Path(storyboard_path)
        if sp.exists():
            sb = json.loads(sp.read_text(encoding="utf-8"))
    plan = None
    if plan_path:
        pp = Path(plan_path)
        if pp.exists():
            plan = json.loads(pp.read_text(encoding="utf-8"))
    return validate_bound_storyboard(data, sb, plan)
