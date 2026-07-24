"""
Phase 2.4.3C: Render Manifest Validator.

Validates binding_integrity, source_leak_check, per-shot audit fields,
and cross-checks against the bound storyboard.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

RENDER_SCHEMA = "2.4.3c"
RENDER_STRATEGY = "bound_preview_v1"

PROTECTED_FIELDS = frozenset({
    "binding_status", "selection_score",
    "clip_id", "asset_path", "asset_start_sec", "asset_end_sec",
    "asset_duration_sec", "duration_sec", "retrieval_backend",
    "asset_domain", "asset_score", "source_candidate_rank",
    "binding_id",
})


def validate_render_manifest(
    manifest: dict[str, Any],
    bound_storyboard: dict[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Validate a render manifest against schema and bound storyboard."""
    errors: list[str] = []

    # ── Top-level required fields ──
    required = [
        "schema_version", "render_id", "render_fingerprint", "binding_id", "source_type",
        "quality_profile", "output_video", "output_width", "output_height",
        "output_duration_sec", "output_fps", "output_has_audio",
        "shot_count", "rendered_shots", "placeholder_count", "fallback_count",
        "binding_integrity", "source_leak_check",
        "warnings", "resource_cleanup",
    ]
    for f in required:
        if f not in manifest:
            errors.append(f"missing required field: {f}")

    if manifest.get("schema_version") != RENDER_SCHEMA:
        errors.append(f"schema_version: expected '{RENDER_SCHEMA}'")
        return False, errors

    # render_id: execution-unique, format check only
    rid = manifest.get("render_id", "")
    if not isinstance(rid, str) or not rid.startswith("rnd_") or len(rid) < 8:
        errors.append(f"render_id format invalid: {rid}")

    # render_fingerprint: deterministic identity, format check
    rfp = manifest.get("render_fingerprint", "")
    if not isinstance(rfp, str) or not rfp.startswith("rfp_") or len(rfp) < 8:
        errors.append(f"render_fingerprint format invalid: {rfp}")

    # ── Output file ──
    out = manifest.get("output_video", "")
    if out:
        op = Path(out)
        if not op.exists():
            errors.append(f"output_video not found: {out}")
        elif op.stat().st_size == 0:
            errors.append(f"output_video is zero bytes")
    else:
        errors.append("output_video empty")

    # ── Dimensions ──
    w, h = manifest.get("output_width", 0), manifest.get("output_height", 0)
    if w <= 0 or h <= 0:
        errors.append(f"invalid dimensions: {w}x{h}")
    if w % 2 != 0 or h % 2 != 0:
        errors.append(f"odd dimensions: {w}x{h}")

    # ── Counts ──
    if manifest.get("placeholder_count", 0) != 0:
        errors.append(f"placeholder_count={manifest['placeholder_count']} != 0")
    if manifest.get("fallback_count", 0) != 0:
        errors.append(f"fallback_count={manifest['fallback_count']} != 0")

    # ═══════════════════════════════════════════════════════════
    # binding_integrity
    # ═══════════════════════════════════════════════════════════
    bi = manifest.get("binding_integrity")
    if bi is None:
        errors.append("binding_integrity is null — must be an object")
    elif not isinstance(bi, dict):
        errors.append(f"binding_integrity: expected dict, got {type(bi).__name__}")
    else:
        pmc = bi.get("protected_field_mutation_count", -1)
        muts = bi.get("mutations")
        if not isinstance(pmc, int) or pmc < 0:
            errors.append(f"binding_integrity.protected_field_mutation_count: invalid ({pmc})")
        if pmc != 0:
            errors.append(
                f"binding_integrity.protected_field_mutation_count={pmc} — "
                f"must be 0 for successful render")
        if not isinstance(muts, list):
            errors.append("binding_integrity.mutations: must be a list")
        elif len(muts) != pmc:
            errors.append(
                f"binding_integrity: mutations count ({len(muts)}) "
                f"!= protected_field_mutation_count ({pmc})")

    # ═══════════════════════════════════════════════════════════
    # source_leak_check
    # ═══════════════════════════════════════════════════════════
    slc = manifest.get("source_leak_check")
    if slc is None:
        errors.append("source_leak_check is null — must be an object")
    elif not isinstance(slc, dict):
        errors.append(f"source_leak_check: expected dict, got {type(slc).__name__}")
    else:
        slc_status = slc.get("status", "")
        st = manifest.get("source_type", "")
        if st == "test_fixture":
            if slc_status == "pass":
                errors.append(
                    "source_leak_check.status='pass' on test_fixture — "
                    "must be 'not_applicable_test_fixture'")
            elif slc_status not in ("not_applicable_test_fixture", "unknown"):
                errors.append(
                    f"source_leak_check.status='{slc_status}' on test_fixture "
                    f"— expected 'not_applicable_test_fixture'")
        elif st == "real_chain":
            if slc_status == "fail":
                errors.append("source_leak_check.status='fail' — source leak detected")
            if slc_status == "not_applicable_test_fixture":
                errors.append(
                    "source_leak_check.status='not_applicable_test_fixture' "
                    "on real_chain — must be 'executed' or 'pass'")

    # ═══════════════════════════════════════════════════════════
    # rendered_shots
    # ═══════════════════════════════════════════════════════════
    shot_count = manifest.get("shot_count", 0)
    rendered = manifest.get("rendered_shots", [])
    if shot_count != len(rendered):
        errors.append(f"shot_count={shot_count} != len(rendered_shots)={len(rendered)}")
    if shot_count == 0:
        errors.append("shot_count is 0")

    required_shot_fields = [
        "shot_id", "clip_id", "bound_asset_path", "actual_asset_path",
        "bound_start_sec", "bound_end_sec", "actual_start_sec", "actual_end_sec",
        "candidate_start_sec", "candidate_end_sec",
        "target_duration_sec", "actual_rendered_duration_sec",
        "protected_fields_match", "retrieval_backend", "source_candidate_rank",
    ]

    for i, rs in enumerate(rendered):
        pfx = f"rendered_shots[{i}]"
        for f in required_shot_fields:
            if f not in rs:
                errors.append(f"{pfx}: missing field '{f}'")

        # protected_fields_match must be true
        pfm = rs.get("protected_fields_match")
        if pfm is not True:
            errors.append(
                f"{pfx}: protected_fields_match={pfm} — must be true")

        # bound vs actual consistency
        bap = rs.get("bound_asset_path", "")
        aap = rs.get("actual_asset_path", "")
        if bap and aap:
            n1 = str(Path(bap).resolve())
            n2 = str(Path(aap).resolve())
            if n1 != n2:
                errors.append(
                    f"{pfx}: asset_path mismatch — "
                    f"bound='{bap}' actual='{aap}'")

        bcs = rs.get("bound_start_sec")
        acs = rs.get("actual_start_sec")
        if bcs is not None and acs is not None and bcs != acs:
            errors.append(
                f"{pfx}: start_sec mismatch — "
                f"bound={bcs} actual={acs}")

        bce = rs.get("bound_end_sec")
        ace = rs.get("actual_end_sec")
        if bce is not None and ace is not None and bce != ace:
            errors.append(
                f"{pfx}: end_sec mismatch — "
                f"bound={bce} actual={ace}")

        # ── Candidate range validation ──
        # Every rendered_shot must have actual interval within candidate bounds.
        # EPSILON allows for floating-point rounding at the edges.
        EPSILON = 0.001
        cs = rs.get("candidate_start_sec")
        ce = rs.get("candidate_end_sec")
        ras = rs.get("actual_start_sec")
        rae = rs.get("actual_end_sec")

        has_candidate = (
            cs is not None and ce is not None
            and isinstance(cs, (int, float))
            and isinstance(ce, (int, float))
            and not (isinstance(cs, float) and (cs != cs))  # NaN check
            and not (isinstance(ce, float) and (ce != ce))
        )
        has_actual = (
            ras is not None and rae is not None
            and isinstance(ras, (int, float))
            and isinstance(rae, (int, float))
            and not (isinstance(ras, float) and (ras != ras))
            and not (isinstance(rae, float) and (rae != rae))
        )

        if has_candidate and has_actual:
            if ce < cs:
                errors.append(
                    f"{pfx} shot#{rs.get('shot_id', '?')}: "
                    f"candidate_end_sec ({ce}) < candidate_start_sec ({cs})")
            if rae < ras:
                errors.append(
                    f"{pfx} shot#{rs.get('shot_id', '?')}: "
                    f"actual_end_sec ({rae}) < actual_start_sec ({ras})")
            if ras < cs - EPSILON:
                errors.append(
                    f"{pfx} shot#{rs.get('shot_id', '?')}: "
                    f"actual range [{ras}, {rae}] exceeds candidate range "
                    f"[{cs}, {ce}] — actual_start < candidate_start")
            if rae > ce + EPSILON:
                errors.append(
                    f"{pfx} shot#{rs.get('shot_id', '?')}: "
                    f"actual range [{ras}, {rae}] exceeds candidate range "
                    f"[{cs}, {ce}] — actual_end > candidate_end")
        elif has_candidate and not has_actual:
            errors.append(
                f"{pfx} shot#{rs.get('shot_id', '?')}: "
                f"candidate range present but actual range missing/invalid")
        elif has_actual and not has_candidate:
            errors.append(
                f"{pfx} shot#{rs.get('shot_id', '?')}: "
                f"actual range present but candidate range missing/invalid")

        # Check protected_field_mismatches is empty
        mismatches = rs.get("protected_field_mismatches")
        if mismatches and len(mismatches) > 0:
            errors.append(
                f"{pfx}: protected_field_mismatches not empty: {mismatches}")

    # ── Cross-validate with bound storyboard ──
    if bound_storyboard:
        sb_shots = bound_storyboard.get("storyboard", [])
        if len(sb_shots) != shot_count:
            errors.append(
                f"shot count mismatch: manifest={shot_count} bound={len(sb_shots)}")
        for i, (rs, ss) in enumerate(zip(rendered, sb_shots)):
            rid = int(rs.get("shot_id", 0))
            sid = int(ss.get("shot_id", i + 1))
            if rid != sid:
                errors.append(f"rendered_shots[{i}]: shot_id={rid} != bound={sid}")
            rc = rs.get("clip_id", "")
            sc = ss.get("clip_id", "")
            if rc and sc and rc != sc:
                errors.append(f"rendered_shots[{i}]: clip_id mismatch: {rc} vs {sc}")

    return len(errors) == 0, errors


def validate_manifest_file(
    manifest_path: str | Path,
    bound_path: str | Path | None = None,
) -> tuple[bool, list[str]]:
    """Validate a render manifest JSON file."""
    mp = Path(manifest_path)
    if not mp.exists():
        return False, [f"Manifest file not found: {mp}"]
    data = json.loads(mp.read_text(encoding="utf-8"))
    bound = None
    if bound_path:
        bp = Path(bound_path)
        if bp.exists():
            bound = json.loads(bp.read_text(encoding="utf-8"))
    return validate_render_manifest(data, bound)
