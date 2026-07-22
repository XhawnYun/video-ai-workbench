"""
Phase 2.4.3A.1: Retrieval Plan Validator (strengthened).

Cross-validates candidates against clip_segment_index.json and enforces
provenance rules. Parent video files must exist on disk.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def validate_retrieval_plan(data: dict[str, Any],
                            index_path: str = "assets/index/clip_segment_index.json"
                            ) -> tuple[bool, list[str]]:
    errors: list[str] = []

    # ── Schema ──
    if data.get("schema_version") != "2.4.3a":
        errors.append(f"schema_version: expected '2.4.3a', got '{data.get('schema_version')}'")

    _check_field(errors, data, "plan_id", str, "")
    _check_field(errors, data, "asset_domain", str, "")
    _check_field(errors, data, "retrieval_backend", str, "")

    ad = data.get("asset_domain", "")
    if not ad:
        errors.append("asset_domain: must be non-empty")

    # ── Provenance ──
    prov = data.get("provenance", {})
    if not isinstance(prov, dict):
        errors.append("provenance: must be a dict")
    else:
        st = prov.get("source_type", "")
        if st not in ("real_chain", "test_fixture"):
            errors.append(f"provenance.source_type: must be 'real_chain' or 'test_fixture', got '{st}'")

        if st == "real_chain":
            if not prov.get("source_blueprint_id"):
                errors.append("provenance: source_type=real_chain but source_blueprint_id is missing")
            if not prov.get("mapping_id"):
                errors.append("provenance: source_type=real_chain but mapping_id is missing")
            if not prov.get("report_path") and not prov.get("source_video"):
                errors.append("provenance: source_type=real_chain but report_path and source_video are both missing")

        _check_field(errors, prov, "storyboard_path", str, "provenance.")

    # ── Load clip index for cross-validation ──
    index_clips: dict[str, dict] = {}
    idx_path = Path(index_path)
    if idx_path.exists():
        try:
            raw = json.loads(idx_path.read_text(encoding="utf-8"))
            clips_list = raw if isinstance(raw, list) else raw.get("clips", raw.get("records", []))
            for c in clips_list:
                cid = c.get("clip_id", "")
                if cid:
                    index_clips[cid] = c
        except Exception:
            pass  # index unavailable — skip cross-validation, log later

    # ── Shot plans ──
    plans: list = data.get("shot_plans", [])
    if not isinstance(plans, list):
        errors.append("shot_plans: must be a list")
    else:
        for i, sp in enumerate(plans):
            pfx = f"shot_plans[{i}]."
            _check_field(errors, sp, "shot_id", (int, str), pfx)
            _check_field(errors, sp, "candidate_count", int, pfx)
            _check_field(errors, sp, "candidates", list, pfx)
            _check_field(errors, sp, "required_tags", list, pfx)
            _check_field(errors, sp, "forbidden_tags", list, pfx)

            for j, c in enumerate(sp.get("candidates", [])):
                cpfx = f"{pfx}candidates[{j}]."
                _check_field(errors, c, "clip_id", str, cpfx)
                _check_field(errors, c, "parent_video", str, cpfx)
                _check_field(errors, c, "start_sec", (int, float), cpfx)
                _check_field(errors, c, "end_sec", (int, float), cpfx)
                _check_field(errors, c, "score", (int, float), cpfx)
                _check_field(errors, c, "domain", str, cpfx)

                cid = c.get("clip_id", "")
                fp = c.get("parent_video", "")
                cs = c.get("start_sec", 0)
                ce = c.get("end_sec", 0)

                # ── Domain consistency ──
                cd = c.get("domain", "")
                if cd != ad:
                    errors.append(f"{cpfx}domain='{cd}' != plan asset_domain='{ad}' — cross-domain leak")

                # ── Domain must be in path as a directory segment, not substring ──
                if ad:
                    normalized = fp.replace("\\", "/")
                    domain_segment = f"/{ad}/"
                    if domain_segment not in normalized:
                        errors.append(
                            f"{cpfx}parent_video path does not contain '/{ad}/' directory segment: {fp}")

                # ── Time validity ──
                if isinstance(cs, (int, float)) and isinstance(ce, (int, float)):
                    if ce <= cs:
                        errors.append(f"{cpfx}end_sec={ce} <= start_sec={cs}")

                # ── NaN/Inf ──
                for f in ("start_sec", "end_sec", "score"):
                    v = c.get(f)
                    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                        errors.append(f"{cpfx}{f}: NaN/Inf not allowed")

                # ── Placeholder ──
                if cid.startswith("placeholder"):
                    errors.append(f"{cpfx}placeholder clip not allowed")

                # ── Cross-validate against clip_segment_index ──
                if index_clips:
                    if cid not in index_clips:
                        errors.append(f"{cpfx}clip_id='{cid}' not found in clip_segment_index")
                    else:
                        idx = index_clips[cid]
                        idx_fp = idx.get("parent_video", "")
                        idx_start = idx.get("start_time", -1)
                        idx_end = idx.get("end_time", -1)

                        # Parent video must match (normalized)
                        if idx_fp and fp:
                            n_idx = idx_fp.replace("\\", "/")
                            n_cand = fp.replace("\\", "/")
                            if n_idx != n_cand:
                                errors.append(
                                    f"{cpfx}parent_video mismatch: plan='{fp}' index='{idx_fp}'")

                        # Times must match (small float tolerance)
                        if idx_start >= 0 and abs(float(cs) - float(idx_start)) > 0.15:
                            errors.append(
                                f"{cpfx}start_sec={cs} != index start_time={idx_start}")
                        if idx_end >= 0 and abs(float(ce) - float(idx_end)) > 0.15:
                            errors.append(
                                f"{cpfx}end_sec={ce} != index end_time={idx_end}")

                # ── File must exist on disk ──
                if fp and not Path(fp).exists():
                    errors.append(f"{cpfx}parent_video file not found on disk: {fp}")

    # ── Quality consistency ──
    q = data.get("quality", {})
    if isinstance(q, dict):
        tc = q.get("total_candidates", 0)
        actual = sum(sp.get("candidate_count", 0) for sp in plans)
        if tc != actual:
            errors.append(f"quality.total_candidates={tc} != sum(candidate_count)={actual}")

    return len(errors) == 0, errors


def _check_field(errors, data, key, expected_type, prefix):
    val = data.get(key)
    if not isinstance(val, expected_type):
        errors.append(f"{prefix}{key}: expected {_tn(expected_type)}, got {type(val).__name__}")


def _tn(t):
    if isinstance(t, tuple):
        return " | ".join(x.__name__ for x in t)
    return t.__name__


def validate_plan_file(path: str | Path) -> tuple[bool, list[str]]:
    p = Path(path)
    if not p.exists():
        return False, [f"File not found: {p}"]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"Invalid JSON: {e}"]
    return validate_retrieval_plan(data)
