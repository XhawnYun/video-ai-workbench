"""
Phase 2.4.3A.3: Retrieval Plan Validator with source exclusion checks.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from src.assets.clip_analyzer import resolve_clip_segment_index_path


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


def validate_retrieval_plan(data: dict[str, Any],
                            index_path: str = "assets/index/clip_segment_index.json",
                            *,
                            metadata_root: str | None = None,
                            allow_production_fallback: bool = True,
                            ) -> tuple[bool, list[str]]:
    errors: list[str] = []

    # ── Resolve index path (respect explicit index_path when no metadata_root) ──
    DEFAULT_INDEX_PATH = "assets/index/clip_segment_index.json"
    if metadata_root is not None:
        resolved = resolve_clip_segment_index_path(
            metadata_root=metadata_root,
            allow_production_fallback=allow_production_fallback,
        )
    elif index_path and str(index_path) != DEFAULT_INDEX_PATH:
        resolved = Path(index_path)
    else:
        resolved = resolve_clip_segment_index_path(
            metadata_root=None,
            allow_production_fallback=allow_production_fallback,
        )
    index_path = str(resolved) if resolved is not None else ""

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
                errors.append("provenance: source_type=real_chain but source_blueprint_id missing")
            if not prov.get("mapping_id"):
                errors.append("provenance: source_type=real_chain but mapping_id missing")
            if not prov.get("report_path") and not prov.get("source_video"):
                errors.append("provenance: source_type=real_chain but report_path and source_video missing")
        _check_field(errors, prov, "storyboard_path", str, "provenance.")

    # ── Source exclusion ──
    se = data.get("source_exclusion", {})
    if not isinstance(se, dict):
        errors.append("source_exclusion: must be a dict")
    else:
        if not se.get("enabled"):
            errors.append("source_exclusion.enabled: must be true")
        sv = se.get("source_video") or ""
        expected_sha1 = _file_sha1(sv) if sv and Path(sv).exists() else ""
        plan_sha1 = se.get("source_sha1", "")
        if sv and expected_sha1:
            if plan_sha1 != expected_sha1:
                errors.append(f"source_exclusion.source_sha1 mismatch: plan={plan_sha1} actual={expected_sha1}")

        excl_list = se.get("excluded_candidates", [])
        if not isinstance(excl_list, list):
            errors.append("source_exclusion.excluded_candidates: must be a list")
        if se.get("excluded_candidate_count", 0) != len(excl_list):
            errors.append(f"excluded_candidate_count={se.get('excluded_candidate_count')} != len(excluded_candidates)={len(excl_list)}")

        by_reason = se.get("excluded_by_reason", {})
        if isinstance(by_reason, dict):
            actual = {"exact_path": 0, "same_content_sha1": 0, "explicit_lineage": 0}
            for ec in excl_list:
                r = ec.get("reason", "")
                if r in actual:
                    actual[r] += 1
            for k in actual:
                if by_reason.get(k, 0) != actual[k]:
                    errors.append(f"excluded_by_reason.{k}: plan={by_reason.get(k)} actual={actual[k]}")

        # Collect excluded clip_ids
        excluded_ids = {ec.get("clip_id", "") for ec in excl_list}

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
            pass

    # ── Shot plans ──
    plans: list = data.get("shot_plans", [])
    source_norm = str(Path(sv).resolve()).replace("\\", "/") if sv else ""

    if not isinstance(plans, list):
        errors.append("shot_plans: must be a list")
    else:
        for i, sp in enumerate(plans):
            pfx = f"shot_plans[{i}]."
            _check_field(errors, sp, "shot_id", (int, str), pfx)
            _check_field(errors, sp, "candidate_count", int, pfx)
            _check_field(errors, sp, "candidates", list, pfx)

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

                # ── Source leak check ──
                if cid in excluded_ids:
                    errors.append(f"{cpfx}clip_id='{cid}' appears in excluded_candidates — source leak")

                fnorm = str(Path(fp).resolve()).replace("\\", "/") if fp else ""
                if source_norm and fnorm == source_norm:
                    errors.append(f"{cpfx}parent_video matches source_video path — source leak")

                if sv and expected_sha1:
                    c_sha1 = _file_sha1(fp) if fp and Path(fp).exists() else ""
                    if c_sha1 and c_sha1 == expected_sha1:
                        errors.append(f"{cpfx}parent_video SHA1 matches source — same_content_sha1 leak")

                # ── Domain ──
                cd = c.get("domain", "")
                if cd != ad:
                    errors.append(f"{cpfx}domain='{cd}' != plan asset_domain='{ad}'")

                if ad:
                    if f"/{ad}/" not in fnorm:
                        errors.append(f"{cpfx}path missing '/{ad}/' directory segment: {fp}")

                # ── Time ──
                cs = c.get("start_sec", 0)
                ce = c.get("end_sec", 0)
                if isinstance(cs, (int, float)) and isinstance(ce, (int, float)):
                    if ce <= cs:
                        errors.append(f"{cpfx}end_sec={ce} <= start_sec={cs}")

                # ── NaN ──
                for f in ("start_sec", "end_sec", "score"):
                    v = c.get(f)
                    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                        errors.append(f"{cpfx}{f}: NaN/Inf not allowed")

                # ── Placeholder ──
                if cid.startswith("placeholder"):
                    errors.append(f"{cpfx}placeholder clip not allowed")

                # ── Cross-validate against index ──
                if index_clips:
                    if cid not in index_clips:
                        errors.append(f"{cpfx}clip_id='{cid}' not found in clip_segment_index")
                    else:
                        idx = index_clips[cid]
                        idx_fp = idx.get("parent_video", "")
                        idx_start = idx.get("start_time", -1)
                        idx_end = idx.get("end_time", -1)
                        if idx_fp and fp:
                            if idx_fp.replace("\\", "/") != fp.replace("\\", "/"):
                                errors.append(f"{cpfx}parent_video mismatch index")
                        if idx_start >= 0 and abs(float(cs) - float(idx_start)) > 0.15:
                            errors.append(f"{cpfx}start_sec={cs} != index={idx_start}")
                        if idx_end >= 0 and abs(float(ce) - float(idx_end)) > 0.15:
                            errors.append(f"{cpfx}end_sec={ce} != index={idx_end}")

                # ── File exists ──
                if fp and not Path(fp).exists():
                    errors.append(f"{cpfx}file not found: {fp}")

    # ── Quality ──
    q = data.get("quality", {})
    if isinstance(q, dict):
        tc = q.get("total_candidates", 0)
        actual = sum(sp.get("candidate_count", 0) for sp in plans)
        if tc != actual:
            errors.append(f"quality.total_candidates={tc} != sum={actual}")

    return len(errors) == 0, errors


def _check_field(errors, data, key, expected_type, prefix):
    val = data.get(key)
    if not isinstance(val, expected_type):
        errors.append(f"{prefix}{key}: expected {_tn(expected_type)}, got {type(val).__name__}")


def _tn(t):
    if isinstance(t, tuple):
        return " | ".join(x.__name__ for x in t)
    return t.__name__


def validate_plan_file(path: str | Path, *,
                       metadata_root: str | None = None,
                       allow_production_fallback: bool = True) -> tuple[bool, list[str]]:
    p = Path(path)
    if not p.exists():
        return False, [f"File not found: {p}"]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"Invalid JSON: {e}"]
    return validate_retrieval_plan(data, metadata_root=metadata_root,
                                   allow_production_fallback=allow_production_fallback)
