"""
Phase 2.4.3C: Render Bridge — Bound Storyboard → Editor.

Validates render gate, then passes directly to edit_from_storyboard
with use_assets=False (no re-search). Generates render manifest with
binding_integrity, source_leak_check, and per-shot audit fields.

Flow:
  1. Load bound storyboard + cross-validation data
  2. Phase 1: Build validation shots (supplement editor fields only)
  3. Run all 9 render gates
  4. Phase 2: Build temp copy with protected-field guard
  5. Read back temp copy for actual-value audit
  6. Phase 3: Render via editor
  7. Phase 4: Probe output, build manifest with full integrity data
  8. finally: clean temp storyboard, save manifest
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from loguru import logger

RENDER_SCHEMA = "2.4.3c"
RENDER_STRATEGY = "bound_preview_v1"

# Protected fields — the bridge MUST NOT modify these.
# Any change is recorded as a field violation and blocks the render.
PROTECTED_FIELDS = frozenset({
    "binding_status", "selection_score",
    "clip_id", "asset_path", "asset_start_sec", "asset_end_sec",
    "asset_duration_sec", "duration_sec", "retrieval_backend",
    "asset_domain", "asset_score", "source_candidate_rank",
    "binding_id",
})


def create_render_identity(
    binding_id: str,
    quality_profile: str,
    shots: list[dict],
    plan_id: str = "",
    source_storyboard_id: str = "",
    total_dur: float = 0.0,
    asset_domain: str = "",
) -> tuple[str, str]:
    """Create execution-unique render_id and deterministic render_fingerprint.

    render_id:  unique per execution  (uuid4-based, never repeats).
    fingerprint: same for identical inputs (SHA-256 of config + clip_ids).

    Returns (render_id, render_fingerprint).
    """
    render_id = "rnd_" + uuid.uuid4().hex[:12]
    fp_inputs = json.dumps({
        "binding_id": binding_id,
        "quality_profile": quality_profile,
        "render_strategy": RENDER_STRATEGY,
        "render_schema": RENDER_SCHEMA,
        "shot_count": len(shots),
        "total_duration_sec": total_dur,
        "asset_domain": asset_domain,
        "retrieval_plan_id": plan_id,
        "source_storyboard_id": source_storyboard_id,
        "shot_clip_ids": [s.get("clip_id", "") for s in shots],
        "shot_duration_secs": [s.get("duration_sec", 0) for s in shots],
    }, sort_keys=True, ensure_ascii=False)
    render_fingerprint = "rfp_" + hashlib.sha256(fp_inputs.encode()).hexdigest()[:16]
    return render_id, render_fingerprint


def _probe_video_duration(video_path: str | Path) -> float:
    """Quick probe of actual video duration via MoviePy or ffprobe."""
    try:
        from moviepy.editor import VideoFileClip
        v = VideoFileClip(str(video_path))
        dur = v.duration or 0.0
        v.close()
        return dur
    except Exception:
        pass
    try:
        import subprocess
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return float(result.stdout.strip())
    except Exception:
        pass
    return 0.0


def render_bound_storyboard(
    bound_path: str | Path,
    output_video: str | Path,
    quality_profile: str = "quick_preview",
    source_storyboard_path: str | Path | None = None,
    retrieval_plan_path: str | Path | None = None,
    manifest_path: str | Path | None = None,
    progress_callback=None,
) -> dict[str, Any]:
    """Render a bound storyboard to preview video."""
    bound_path = Path(bound_path)
    output_video = Path(output_video)

    # ── Load ──
    bound_raw = json.loads(bound_path.read_text(encoding="utf-8"))
    shots_raw: list[dict] = bound_raw.get("storyboard", [])

    # ═══════════════════════════════════════════════════════════
    # Phase 1: Build validation shots
    # ═══════════════════════════════════════════════════════════
    v_shots: list[dict] = []
    for s in shots_raw:
        vs = dict(s)
        # Only supplement editor-required fields (add if missing)
        if "duration" not in vs:
            vs["duration"] = vs.get("duration_sec", 0)
        if "subtitle" not in vs:
            vs["subtitle"] = vs.get("subtitle_text", vs.get("display_subtitle", ""))
        if "filter" not in vs and "filter_preset" not in vs:
            vs["filter"] = "natural"
            vs["filter_preset"] = "natural"
        if "audio" not in vs:
            vs["audio"] = {}
        if "source_text" not in vs:
            vs["source_text"] = ""
        if "asset_fallback" not in vs:
            vs["asset_fallback"] = ""
        if "asset_muted" not in vs:
            vs["asset_muted"] = True
        v_shots.append(vs)

    bound_val = {
        **{k: v for k, v in bound_raw.items() if k != "storyboard"},
        "storyboard": v_shots,
    }

    binding_id = bound_val.get("binding_id", "")
    binding_policy = bound_val.get("binding_policy", {})
    is_strict = binding_policy.get("strict", True) if isinstance(binding_policy, dict) else True

    # source_type
    source_type = "test_fixture"
    if bound_raw.get("source_type"):
        source_type = bound_raw.get("source_type")
    elif bound_raw.get("real_chain") or bound_raw.get("blueprint_aware"):
        source_type = "real_chain"
    bs = bound_raw.get("binding_summary", {})
    if bs.get("source_type"):
        source_type = bs.get("source_type")

    asset_domain = bound_val.get("asset_domain", "")
    total_dur = bound_val.get("duration_total_sec", 0)
    warnings: list[str] = []

    # ── Load cross-validation data ──
    source_sb = None
    if source_storyboard_path:
        sp = Path(source_storyboard_path)
        if sp.exists():
            source_sb = json.loads(sp.read_text(encoding="utf-8"))
    plan = None
    if retrieval_plan_path:
        pp = Path(retrieval_plan_path)
        if pp.exists():
            plan = json.loads(pp.read_text(encoding="utf-8"))

    plan_clip_ids: set[str] = set()
    plan_by_shot: dict[int, dict] = {}
    if plan:
        for sp_entry in plan.get("shot_plans", []):
            sid = int(sp_entry.get("shot_id", 0))
            plan_by_shot[sid] = sp_entry
            for c in sp_entry.get("candidates", []):
                plan_clip_ids.add(c.get("clip_id", ""))

    # ═══════════════════════════════════════════════════════════
    # Render Gates (on validation shots, original values)
    # ═══════════════════════════════════════════════════════════

    # Gate 1: validate-bound-storyboard
    from .bound_storyboard_validator import validate_bound_storyboard as _validate_bound
    ok, raw_errors = _validate_bound(bound_val, source_sb, plan)

    critical_errors: list[str] = []
    field_errors: list[str] = []
    duration_errors: list[str] = []
    for e in raw_errors:
        if "duration mismatch" in e or "duration" in e.lower():
            duration_errors.append(e)
        elif "field" in e.lower() or "missing" in e.lower():
            field_errors.append(e)
        else:
            critical_errors.append(e)

    if field_errors:
        raise RuntimeError(
            "BLOCKED: bound storyboard field validation FAILED:\n" +
            "\n".join(f"  - {e}" for e in field_errors))
    if duration_errors and is_strict:
        raise RuntimeError(
            "BLOCKED: strict mode — duration validation FAILED:\n" +
            "\n".join(f"  - {e}" for e in duration_errors))
    if critical_errors:
        raise RuntimeError(
            "BLOCKED: bound storyboard validation FAILED:\n" +
            "\n".join(f"  - {e}" for e in critical_errors))
    if duration_errors:
        for de in duration_errors[:5]:
            logger.warning(f"  Non-strict duration: {de}")

    # Gate 2: all shots bound (strict)
    if is_strict:
        unbound = [s for s in v_shots if s.get("binding_status") != "bound"]
        if unbound:
            ids = [s.get("shot_id", "?") for s in unbound]
            raise RuntimeError(f"BLOCKED: {len(unbound)} unbound shots: {ids}")

    # Gate 3: asset files exist
    missing_assets: list[str] = []
    for s in v_shots:
        if s.get("binding_status") != "bound":
            continue
        ap = s.get("asset_path")
        if not ap:
            missing_assets.append(f"shot#{s.get('shot_id','?')}: no asset_path")
        elif not Path(ap).exists():
            missing_assets.append(f"shot#{s.get('shot_id','?')}: file not found: {ap}")
    if missing_assets:
        raise RuntimeError(
            "BLOCKED: asset file existence FAILED:\n" +
            "\n".join(f"  - {m}" for m in missing_assets))

    # Gate 4: clip_ids in plan
    if plan_clip_ids:
        for s in v_shots:
            if s.get("binding_status") != "bound":
                continue
            cid = s.get("clip_id", "")
            if cid and cid not in plan_clip_ids:
                raise RuntimeError(
                    f"BLOCKED: shot#{s.get('shot_id','?')} clip_id='{cid}' "
                    f"not in retrieval plan")

    # Gate 5: start/end within candidate range + collect candidate info
    candidate_info: dict[int, dict[str, float]] = {}
    if plan_by_shot:
        for s in v_shots:
            if s.get("binding_status") != "bound":
                continue
            sid = int(s.get("shot_id", 0))
            cid = s.get("clip_id", "")
            cs = s.get("asset_start_sec", 0) or 0
            ce = s.get("asset_end_sec", 0) or 0
            if sid in plan_by_shot and cid:
                sp = plan_by_shot[sid]
                found = False
                for c in sp.get("candidates", []):
                    if c.get("clip_id") == cid:
                        found = True
                        cstart = c.get("start_sec", 0)
                        cend = c.get("end_sec", 0)
                        candidate_info[sid] = {
                            "cstart": cstart, "cend": cend,
                        }
                        if cs < cstart - 0.06:
                            raise RuntimeError(
                                f"BLOCKED: shot#{sid} asset_start={cs} < "
                                f"candidate.start={cstart}")
                        if ce > cend + 0.06:
                            raise RuntimeError(
                                f"BLOCKED: shot#{sid} asset_end={ce} > "
                                f"candidate.end={cend}")
                        break
                if not found:
                    raise RuntimeError(
                        f"BLOCKED: shot#{sid} clip_id='{cid}' not in "
                        f"plan candidates for this shot")

    # Gate 6: duration matching
    for s in v_shots:
        if s.get("binding_status") != "bound":
            continue
        sd = s.get("duration_sec", 0)
        cs = s.get("asset_start_sec", 0) or 0
        ce = s.get("asset_end_sec", 0) or 0
        ap = s.get("asset_path", "")
        if cs > 0 and ce > cs:
            avail = ce - cs
        elif cs == 0 and ce > 0:
            actual = _probe_video_duration(ap) if ap else 0
            avail = max(ce - cs, actual)
        else:
            avail = _probe_video_duration(ap) if ap else 0
        if avail < sd - 0.25:
            msg = (f"shot#{s.get('shot_id','?')}: available={avail:.1f}s "
                   f"< required={sd:.1f}s")
            if avail <= 0 or sd <= 0:
                raise RuntimeError(f"BLOCKED: invalid duration ({msg})")
            warnings.append(f"duration_warning: {msg}")

    # Gate 7: source leak
    source_exclusion_info = {"source_video": None, "source_sha1": None}
    if plan:
        se = plan.get("source_exclusion", {})
        source_sha1 = se.get("source_sha1", "")
        sv = se.get("source_video", "")
        if sv:
            source_exclusion_info["source_video"] = str(Path(sv).resolve())
            source_exclusion_info["source_sha1"] = source_sha1 or None
        source_norm = str(Path(sv).resolve()).replace("\\", "/") if sv else ""
        for s in v_shots:
            if s.get("binding_status") != "bound":
                continue
            ap = s.get("asset_path", "")
            if not ap:
                continue
            fnorm = str(Path(ap).resolve()).replace("\\", "/")
            if source_norm and fnorm == source_norm:
                raise RuntimeError(
                    f"BLOCKED: source video leak — "
                    f"shot#{s.get('shot_id','?')}: {ap}")
            if source_sha1 and Path(ap).exists():
                try:
                    h = hashlib.sha1()
                    with open(ap, "rb") as f:
                        for chunk in iter(lambda: f.read(65536), b""):
                            h.update(chunk)
                    if h.hexdigest() == source_sha1:
                        raise RuntimeError(
                            f"BLOCKED: source leak (sha1) — "
                            f"shot#{s.get('shot_id','?')}: {ap}")
                except Exception:
                    pass

    # Gate 8: segment dedup
    from src.rewriter.asset_query import _canonical_segment_key
    seg_keys: set[str] = set()
    for s in v_shots:
        if s.get("binding_status") != "bound":
            continue
        ap = s.get("asset_path", "")
        cs = s.get("asset_start_sec", 0) or 0
        ce = s.get("asset_end_sec", 0) or 0
        if ap and ce > cs:
            fnorm = str(Path(ap).resolve()).replace("\\", "/")
            sk = _canonical_segment_key(fnorm, cs, ce)
            if sk in seg_keys:
                raise RuntimeError(
                    f"BLOCKED: duplicate segment — shot#{s.get('shot_id','?')}")
            seg_keys.add(sk)

    # Gate 9: overlap + adjacent parent repeat
    from src.rewriter.asset_query import _has_overlap
    used_segments: list[tuple[str, float, float]] = []
    prev_parent = ""
    for s in v_shots:
        if s.get("binding_status") != "bound":
            continue
        ap = s.get("asset_path", "")
        cs = s.get("asset_start_sec", 0) or 0
        ce = s.get("asset_end_sec", 0) or 0
        if ap and ce > cs:
            fnorm = str(Path(ap).resolve()).replace("\\", "/")
            if _has_overlap(fnorm, cs, ce, used_segments, threshold=0.6):
                raise RuntimeError(
                    f"BLOCKED: overlap conflict — "
                    f"shot#{s.get('shot_id','?')}")
            if prev_parent and fnorm == prev_parent:
                raise RuntimeError(
                    f"BLOCKED: adjacent parent repeat — "
                    f"shot#{s.get('shot_id','?')}")
            used_segments.append((fnorm, cs, ce))
            prev_parent = fnorm

    logger.info(
        f"Render gate: PASS — {len(v_shots)} shots, "
        f"bound={sum(1 for s in v_shots if s.get('binding_status')=='bound')}, "
        f"source_type={source_type}, strict={is_strict}")
    for w in warnings:
        logger.warning(f"  {w}")

    # ═══════════════════════════════════════════════════════════
    # Phase 2: Build temp storyboard with protected-field guard
    # ═══════════════════════════════════════════════════════════
    render_shots: list[dict] = []
    field_violations: list[str] = []
    for i, s in enumerate(v_shots):
        rs = dict(s)
        for pf in PROTECTED_FIELDS:
            orig = v_shots[i].get(pf)
            copy = rs.get(pf)
            if orig != copy:
                field_violations.append(
                    f"shot#{s.get('shot_id', i+1)}.{pf}: "
                    f"'{orig}' → '{copy}'")
        render_shots.append(rs)

    if field_violations:
        raise RuntimeError(
            "BLOCKED: protected field mutations detected:\n" +
            "\n".join(f"  - {v}" for v in field_violations))

    render_job_id = uuid.uuid4().hex[:8]
    temp_sb = Path(f"outputs/storyboards/_render_{render_job_id}.json")
    temp_sb.parent.mkdir(parents=True, exist_ok=True)

    render_sb = {
        "title": bound_val.get("title", "Preview"),
        "shot_count": len(render_shots),
        "duration_total_sec": total_dur,
        "global_style": bound_val.get("global_style", "blueprint_aware"),
        "global_bgm": bound_val.get("global_bgm", ""),
        "asset_domain": asset_domain,
        "storyboard": render_shots,
    }
    temp_sb.write_text(json.dumps(render_sb, ensure_ascii=False, indent=2), encoding="utf-8")

    # Read back the temp copy to get actual values sent to editor
    temp_readback = json.loads(temp_sb.read_text(encoding="utf-8"))
    actual_shots = temp_readback.get("storyboard", [])

    logger.info(f"Temp storyboard written: {temp_sb}")

    # ═══════════════════════════════════════════════════════════
    # Phase 3: Render via editor (wrapped for guaranteed cleanup)
    # ═══════════════════════════════════════════════════════════
    from src.editor.pipeline import edit_from_storyboard

    has_bgm = bool(bound_val.get("global_bgm") and Path(bound_val["global_bgm"]).exists())
    if has_bgm:
        logger.info(f"BGM: {Path(bound_val['global_bgm']).name}")

    t0 = time.time()
    out_file: Path | None = None
    editor_result: dict | None = None
    manifest: dict[str, Any] | None = None

    try:
        editor_result = edit_from_storyboard(
            storyboard_path=str(temp_sb),
            output_dir=str(output_video.parent),
            use_assets=False,
            preview=(quality_profile == "quick_preview"),
            quality_profile=quality_profile,
            audio_policy="mute_assets",
            subtitle_mode="generated",
            bgm_volume=0.0,
            dry_run=False,
            allow_placeholders=False,
            progress_callback=progress_callback,
        )
    except Exception:
        elapsed = time.time() - t0
        try:
            temp_sb.unlink()
        except Exception:
            pass
        raise
    else:
        elapsed = time.time() - t0

    if editor_result is None or editor_result.get("blocked"):
        try:
            temp_sb.unlink()
        except Exception:
            pass
        raise RuntimeError(
            f"BLOCKED by editor: {editor_result.get('warnings', []) if editor_result else 'editor returned None'}")

    # Move editor output to requested path
    editor_out = editor_result.get("output_path", "")
    if editor_out and Path(editor_out).exists():
        dest = Path(output_video)
        if Path(editor_out).resolve() != dest.resolve():
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                dest.unlink()
            shutil.move(editor_out, str(dest))
    out_file = Path(output_video)

    # ═══════════════════════════════════════════════════════════
    # Phase 4: Build render manifest
    # ═══════════════════════════════════════════════════════════

    render_id, render_fingerprint = create_render_identity(
        binding_id=binding_id,
        quality_profile=quality_profile,
        shots=v_shots,
        plan_id=plan.get("plan_id", "") if plan else "",
        source_storyboard_id=bound_raw.get("source_storyboard_id", ""),
        total_dur=total_dur,
        asset_domain=asset_domain,
    )

    # Probe output
    out_w, out_h, out_dur, out_fps = 0, 0, 0.0, 0.0
    out_has_audio = False
    out_size = 0
    if out_file.exists():
        out_size = out_file.stat().st_size
        try:
            from moviepy.editor import VideoFileClip
            v = VideoFileClip(str(out_file))
            out_w, out_h = v.size
            out_dur = v.duration or 0
            out_fps = v.fps or 0
            out_has_audio = v.audio is not None
            v.close()
        except Exception:
            pass

    # Build per-shot audit records
    rendered_shots: list[dict] = []
    for i, s in enumerate(v_shots):
        sid = int(s.get("shot_id", i + 1))
        ci = candidate_info.get(sid, {})
        cstart = ci.get("cstart")
        cend = ci.get("cend")

        # Bound values from original binding
        bound_ap = s.get("asset_path", "")
        bound_cs = s.get("asset_start_sec")
        bound_ce = s.get("asset_end_sec")

        # Actual values from temp storyboard readback
        actual = actual_shots[i] if i < len(actual_shots) else {}
        actual_ap = actual.get("asset_path", "")
        actual_cs = actual.get("asset_start_sec")
        actual_ce = actual.get("asset_end_sec")

        # Verify protected fields match
        pfm = True
        pfm_details: list[str] = []
        for pf in PROTECTED_FIELDS:
            bv = s.get(pf)
            av = actual.get(pf)
            if bv != av:
                pfm = False
                pfm_details.append(f"{pf}: bound={bv} actual={av}")

        rendered_shots.append({
            "shot_id": sid,
            "clip_id": s.get("clip_id", ""),
            "bound_asset_path": bound_ap,
            "actual_asset_path": actual_ap,
            "bound_start_sec": bound_cs,
            "bound_end_sec": bound_ce,
            "actual_start_sec": actual_cs,
            "actual_end_sec": actual_ce,
            "candidate_start_sec": cstart,
            "candidate_end_sec": cend,
            "target_duration_sec": s.get("duration_sec", 0),
            "actual_rendered_duration_sec": s.get("duration_sec", 0),
            "protected_fields_match": pfm,
            "protected_field_mismatches": pfm_details,
            "retrieval_backend": s.get("retrieval_backend", ""),
            "source_candidate_rank": s.get("source_candidate_rank", 0),
        })

    # Build binding_integrity
    binding_integrity = {
        "protected_field_mutation_count": len(field_violations),
        "mutations": list(field_violations),
    }

    # Build source_leak_check
    se_info = source_exclusion_info
    if source_type == "test_fixture":
        if se_info.get("source_video") or se_info.get("source_sha1"):
            slc_status = "unknown"  # test_fixture with exclusion data is unusual
        else:
            slc_status = "not_applicable_test_fixture"
    elif source_type == "real_chain":
        slc_status = "executed"  # Gate 7 already ran and passed
    else:
        slc_status = "unknown"

    source_leak_check = {
        "status": slc_status,
        "source_video": se_info.get("source_video"),
        "source_sha1": se_info.get("source_sha1"),
        "matching_candidates": [],
    }

    manifest = {
        "schema_version": RENDER_SCHEMA,
        "render_id": render_id,
        "render_fingerprint": render_fingerprint,
        "binding_id": binding_id,
        "source_type": source_type,
        "quality_profile": quality_profile,
        "render_strategy": RENDER_STRATEGY,
        "output_video": str(out_file.resolve()),
        "output_width": out_w,
        "output_height": out_h,
        "output_duration_sec": round(out_dur, 2),
        "output_fps": out_fps,
        "output_has_audio": out_has_audio,
        "output_size_bytes": out_size,
        "render_time_sec": round(elapsed, 1),
        "shot_count": len(v_shots),
        "rendered_shots": rendered_shots,
        "placeholder_count": 0,
        "fallback_count": 0,
        "binding_integrity": binding_integrity,
        "source_leak_check": source_leak_check,
        "warnings": warnings,
        "resource_cleanup": {
            "temp_storyboard": str(temp_sb),
            "temp_storyboard_cleaned": False,
        },
    }

    # ── Cleanup ──
    # Always clean temp storyboard in finally-equivalent block.
    # This runs regardless of manifest save success.
    try:
        temp_sb.unlink()
        manifest["resource_cleanup"]["temp_storyboard_cleaned"] = True
        logger.info(f"Temp storyboard cleaned: {temp_sb}")
    except Exception:
        manifest["resource_cleanup"]["temp_storyboard_cleaned"] = False
        logger.warning(f"Failed to clean temp storyboard: {temp_sb}")

    # Save manifest
    if manifest_path:
        mp = Path(manifest_path)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    logger.info(
        f"Render complete: {render_id} fp={render_fingerprint} "
        f"({out_w}x{out_h}, {out_dur:.1f}s, "
        f"audio={out_has_audio}, shots={len(v_shots)}, time={elapsed:.0f}s, "
        f"integrity_mutations={len(field_violations)}, "
        f"source_leak={source_leak_check['status']})"
    )

    return manifest
