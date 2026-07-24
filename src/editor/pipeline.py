"""
Video editing pipeline — end-to-end: storyboard JSON → final MP4.

Pipeline:
  1. Load storyboard JSON
  2. (optional) Search & auto-fill assets from library
  3. Dry-run: validate assets & configuration
  4. MoviePy compose (load → fit → filter → subtitle → audio → export)
  5. Report output file stats

CLI:
    python -m src.editor.pipeline --storyboard outputs/storyboards/xxx.json
    python -m src.editor.pipeline --storyboard xxx.json --output outputs/videos/
    python -m src.editor.pipeline --storyboard xxx.json --dry-run
    python -m src.editor.pipeline --storyboard xxx.json --preview
    python -m src.editor.pipeline --storyboard xxx.json --use-assets
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
import pathlib
from typing import Any, Callable, Optional

from loguru import logger

from src.config import get_config

def domain_path(domain: str) -> str:
    m = {"short_drama": "short_drama", "fitness": "fitness", "scenery": "scenery"}
    return m.get(domain, "")


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def edit_from_storyboard(
    storyboard_path: str | Path,
    output_dir: Optional[str | Path] = None,
    dry_run: bool = False,
    preview: bool = False,
    use_assets: bool = False,
    asset_domain: str = "",
    audio_policy: str = "mute_assets",
    bgm_volume: float = 0.0,
    subtitle_mode: str = "generated",
    subtitle_policy: str = "auto",
    fit_mode: str = "auto",
    transition_strength: str = "normal",
    strict_quality: bool = False,
    voiceover_file: str = "",
    hard_subtitle_policy: str = "",
    motion_strength: str = "",
    quality_profile: str = "quick_preview",
    allow_placeholders: bool = False,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> dict[str, Any]:
    """Render a video from a storyboard JSON file.

    Args:
        storyboard_path: Path to the storyboard JSON.
        output_dir: Directory for the output MP4 (default: outputs/videos).
        dry_run: If True, only check asset existence — no rendering.
        preview: If True, render at 480p low resolution for quick preview.
        use_assets: If True, search asset library and auto-fill asset_path.
        progress_callback: Optional fn(percent: int).

    Returns:
        {
            "output_path": str,
            "duration_sec": float,
            "file_size_mb": float,
            "warnings": list[str],
            "dry_run": bool,
            "preview": bool,
        }

    Raises:
        FileNotFoundError: storyboard_path doesn't exist.
        ValueError: storyboard has no shots.
    """
    cfg = get_config()

    # ── Validate inputs ──────────────────────────────────────
    storyboard_path = Path(storyboard_path)
    if not storyboard_path.exists():
        raise FileNotFoundError(
            f"找不到分镜表: {storyboard_path}\n"
            f"  请先运行分镜生成: python -m src.rewriter.script_gen -a <report.json>"
        )

    # ── Enforce FFmpeg + temp dir ────────────────────────────
    _setup_environment(cfg)

    # ── Setup output dir ─────────────────────────────────────
    if output_dir is None:
        output_dir = Path(cfg.paths.outputs_dir) / "videos"
    else:
        output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("=" * 55)
    logger.info(f"视频合成流水线启动: {storyboard_path.name}")

    # ── 1. Load storyboard ───────────────────────────────────
    logger.info("[1/5] 加载分镜表...")
    storyboard = _load_storyboard(storyboard_path)

    title = storyboard.get("title", "output")
    if not asset_domain:
        asset_domain = storyboard.get("asset_domain", "")
    shots: list[dict] = storyboard.get("storyboard", [])
    total_dur = storyboard.get(
        "duration_total_sec",
        sum(s.get("duration_sec", s.get("duration", 0)) for s in shots),
    )

    if not shots:
        raise ValueError(
            f"分镜表不含任何镜头 (文件: {storyboard_path.name})，无法合成\n"
            f"  请检查分镜生成流水线是否正常完成。"
        )

    # Phase 2.2: voiceover-driven shot timing
    if voiceover_file and Path(voiceover_file).exists():
        from src.voiceover.tts import voiceover_duration
        vo_dur = voiceover_duration(voiceover_file)
        if vo_dur > 0:
            # Calculate total narration character count
            char_counts = []
            for s in shots:
                nar = s.get("narration_text", "") or s.get("display_subtitle", "")
                char_counts.append(max(1, len(nar)))
            total_chars = sum(char_counts)
            # Redistribute durations proportionally
            for i, s in enumerate(shots):
                proportion = char_counts[i] / total_chars if total_chars > 0 else 1.0 / len(shots)
                s["duration_sec"] = round(vo_dur * proportion, 1)
                s["duration"] = s["duration_sec"]
            # Adjust last shot to match exact total
            sum_dur = sum(s.get("duration_sec", 0) for s in shots)
            if shots and abs(sum_dur - vo_dur) > 0.1:
                shots[-1]["duration_sec"] = round(shots[-1].get("duration_sec", 0) + vo_dur - sum_dur, 1)
                shots[-1]["duration"] = shots[-1]["duration_sec"]
            total_dur = vo_dur
            logger.info(
                f"  Voiceover-driven timing: {vo_dur:.1f}s total, "
                f"{len(shots)} shots redistributed by narration length"
            )
        else:
            logger.warning(f"  Voiceover probe returned 0 duration: {voiceover_file}")

    if asset_domain:
        logger.info(f"  asset_domain: {asset_domain}")
    # Phase 1.4: audio policy + bgm volume
    if bgm_volume <= 0.0:
        defaults = {"mute_assets": 0.25, "keep_assets": 0.08, "duck_assets": 0.12, "voiceover": 0.18}
        bgm_volume = defaults.get(audio_policy, 0.25)
    logger.info(f"  Audio policy: {audio_policy}")
    logger.info(f"  BGM volume: {bgm_volume}")
    logger.info(f"  Subtitle mode: {subtitle_mode}")
    logger.info(f"  Subtitle policy: {subtitle_policy}")
    logger.info(f"  标题: {title} | 镜头: {len(shots)} | 总时长: {total_dur:.1f}s")

    # ── 2. (Optional) Asset search ───────────────────────────
    if use_assets:
        logger.info("[2/5] 搜索匹配素材...")
        shots = _search_and_fill_assets(shots, asset_domain=asset_domain,
                                        strict_quality=strict_quality,
                                        hard_subtitle_policy=hard_subtitle_policy)
        hits = sum(1 for s in shots if s.get("asset_path"))
        logger.info(f"  素材命中: {hits}/{len(shots)} 镜")

    # ── 3. Validate assets ───────────────────────────────────
    step_num = 3 if use_assets else 2
    logger.info(f"[{step_num}/5] 检查素材可用性...")
    asset_status = _check_assets(shots)
    missing = [s for s in asset_status if not s["ok"]]
    warn_msgs: list[str] = []

    if missing:
        for m in missing:
            msg = f"镜头 #{m['shot_id']}: 素材缺失 '{m['path']}' → 将使用纯色占位"
            logger.warning(f"  {msg}")
            warn_msgs.append(msg)
    else:
        logger.info("  所有素材就绪")

    global_bgm = storyboard.get("global_bgm", "") or _find_global_bgm(shots)
    if global_bgm:
        logger.info(f"BGM: {pathlib.Path(global_bgm).name}")

    # Phase 2.3: fail-fast gate — no placeholders without explicit opt-in
    if missing and not allow_placeholders:
        logger.error(
            f"BLOCKED: {len(missing)}/{len(shots)} shots missing assets. "
            f"Cannot generate video with placeholders unless --allow-placeholders is set."
        )
        for m in missing:
            logger.error(f"  Missing: shot#{m.get('shot_id','?')} — {m.get('path','(no path)')}")
        logger.error(
            "Suggestions: add more clips to assets/production/<domain>, "
            "relax required_tags, or use --allow-placeholders for debug preview."
        )
        return {
            "output_path": "",
            "duration_sec": total_dur,
            "file_size_mb": 0,
            "warnings": warn_msgs + [f"BLOCKED: {len(missing)} missing shots, placeholders disabled"],
            "dry_run": True,
            "preview": preview,
            "asset_ok": len(shots) - len(missing),
            "asset_total": len(shots),
            "blocked": True,
        }

    # ── Dry-run check ────────────────────────────────────────
    if dry_run:
        logger.info("[DRY-RUN] 跳过渲染，仅验证配置...")
        _print_dry_run_info(cfg, shots, missing, global_bgm)
        return {
            "output_path": "",
            "duration_sec": total_dur,
            "file_size_mb": 0,
            "warnings": warn_msgs,
            "dry_run": True,
            "preview": preview,
            "asset_ok": len(shots) - len(missing),
            "asset_total": len(shots),
        }

    # ── 4. Compose ───────────────────────────────────────────
    step_label = f"[{step_num}/5]"
    logger.info(f"{step_label} MoviePy 合成中...")
    from .compose import VideoComposer

    stem = storyboard_path.stem
    if stem.endswith("_storyboard"):
        stem = stem[: -len("_storyboard")]

    # Phase 2.3.4: quality-profile-aware output naming — avoid overwrites
    qp_suffix = quality_profile  # quick_preview / review / final
    expected_suffix = f"_{qp_suffix}"
    if stem.endswith(expected_suffix):
        output_name = f"{stem}.mp4"
    else:
        output_name = f"{stem}_{qp_suffix}.mp4"
    output_path = output_dir / output_name

    composer = VideoComposer(
        resolution=tuple(cfg.editor.resolution),
        fps=cfg.editor.fps,
        video_codec=cfg.editor.video_codec,
        audio_codec=cfg.editor.audio_codec,
        bitrate=cfg.editor.bitrate,
        transition_duration=cfg.editor.default_transition_duration,
    )

    result_path: str = ""
    try:
        result_path = composer.compose(
            shots=shots,
            output_path=str(output_path),
            global_bgm=global_bgm,
            global_bgm_volume=bgm_volume,
            preview=preview,
            audio_policy=audio_policy,
            subtitle_mode=subtitle_mode,
            subtitle_policy=subtitle_policy,
            fit_mode=fit_mode,
            transition_strength=transition_strength,
            voiceover_file=voiceover_file if voiceover_file else None,
            motion_strength=motion_strength,
            quality_profile=quality_profile,
            expected_duration=total_dur,
            progress_callback=progress_callback,
            allow_placeholders=allow_placeholders,
        )
    except Exception as exc:
        logger.error(f"视频合成失败: {exc}")
        # Phase 2.4.3C.2: damaged partial files are cleaned by compose.
        # Do NOT claim to have preserved output — the partial is gone.
        # Only report that render failed.
        raise

    # ── 5. Summary ───────────────────────────────────────────
    logger.info(f"[{step_num + 1}/5] 输出统计...")
    out_file = Path(result_path)
    file_size_mb = (
        out_file.stat().st_size / (1024 * 1024) if out_file.exists() else 0
    )

    logger.info(f"  文件: {result_path}")
    logger.info(f"  时长: {total_dur:.1f}s")
    logger.info(f"  大小: {file_size_mb:.1f} MB")
    if preview:
        logger.info(f"  模式: 预览 (480p)")
    if warn_msgs:
        logger.info(f"  WARNING: {len(warn_msgs)} 个素材缺失（已用占位替代）")
    logger.info("=" * 55)

    return {
        "output_path": str(result_path),
        "duration_sec": total_dur,
        "file_size_mb": round(file_size_mb, 2),
        "warnings": warn_msgs,
        "dry_run": False,
        "preview": preview,
    }


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _load_storyboard(path: Path) -> dict[str, Any]:
    """Load storyboard JSON with UTF-8 encoding."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)  # type: ignore[no-any-return]
    except json.JSONDecodeError as e:
        raise ValueError(f"分镜表 JSON 格式错误: {path}\n{e}") from e
    except UnicodeDecodeError as e:
        raise ValueError(
            f"分镜表编码错误 (请确保文件为 UTF-8): {path}\n"
            f"  可使用 fix_encoding.py 修复: python fix_encoding.py {path}"
        ) from e


def _setup_environment(cfg: Any) -> None:
    """Ensure FFmpeg path and temp dir are configured before MoviePy imports."""
    ffmpeg_exe = cfg.ffmpeg.get("executable", "ffmpeg")
    if ffmpeg_exe and Path(ffmpeg_exe).exists():
        os.environ["IMAGEIO_FFMPEG_EXE"] = ffmpeg_exe
        logger.debug(f"IMAGEIO_FFMPEG_EXE = {ffmpeg_exe}")
    else:
        logger.debug("FFmpeg 路径未配置或不可用，使用系统 PATH")

    temp_dir = cfg.get("temp_dir", "")
    if temp_dir:
        os.environ["TMPDIR"] = temp_dir
        os.environ["TMP"] = temp_dir
        os.environ["TEMP"] = temp_dir
        logger.debug(f"临时目录: {temp_dir}")


def _check_assets(shots: list[dict]) -> list[dict[str, Any]]:
    """Check every shot's asset availability."""
    status: list[dict[str, Any]] = []
    for shot in shots:
        sid = shot.get("shot_id", 0)
        path = shot.get("asset_path", "")
        fallback = shot.get("asset_fallback", "")
        ok = bool(
            (path and Path(path).exists())
            or (fallback and Path(fallback).exists())
        )
        name = Path(path).name if path else "(无)"
        status.append({"shot_id": sid, "path": name, "ok": ok})
    return status


def _find_global_bgm(shots: list[dict]) -> Optional[str]:
    """Pick the first available BGM path from any shot."""
    for shot in shots:
        audio = shot.get("audio", {})
        bgm = audio.get("bgm", "")
        if bgm and Path(bgm).exists():
            return bgm
    return None


def _search_and_fill_assets(shots: list[dict], asset_domain: str = "",
                            strict_quality: bool = False,
                            hard_subtitle_policy: str = "") -> list[dict]:
    """Search asset library + apply Phase 2.1.3 hard_subtitle policy."""
    invalid_cleared = 0
    backfilled = 0
    missing = 0
    existing_kept = 0
    hs_rejected = 0
    domain_info = f" (domain={asset_domain})" if asset_domain else ""

    logger.info(f"  hard subtitle policy: {hard_subtitle_policy or 'keep'}")

    try:
        from src.assets.searcher import AssetSearcher
        searcher = AssetSearcher()

        for shot in shots:
            existing_path = shot.get("asset_path", "")
            if existing_path:
                ep = Path(existing_path)
                if ep.exists():
                    ep_str = str(ep.resolve())
                    if "test_photos" in ep_str or "test_0" in ep.name:
                        logger.info(f"  Clearing forbidden asset: {ep.name}")
                        shot["asset_path"] = ""
                        shot["asset_fallback"] = ""
                        invalid_cleared += 1
                    elif asset_domain:
                        dp = domain_path(asset_domain)
                        if dp and dp not in ep_str.replace("\\", "/"):
                            logger.info(f"  Clearing out-of-domain asset: {ep.name} (domain={asset_domain})")
                            shot["asset_path"] = ""
                            shot["asset_fallback"] = ""
                            invalid_cleared += 1
                        else:
                            # Phase 2.1.3: hard_subtitle_policy check
                            if _reject_hard_subtitle(shot, ep_str, hard_subtitle_policy):
                                shot["asset_path"] = ""
                                shot["asset_fallback"] = ""
                                hs_rejected += 1
                                continue
                            existing_kept += 1
                            continue
                    else:
                        # Phase 2.1.3: hard_subtitle_policy check
                        if _reject_hard_subtitle(shot, str(ep.resolve()), hard_subtitle_policy):
                            shot["asset_path"] = ""
                            shot["asset_fallback"] = ""
                            hs_rejected += 1
                            continue
                        existing_kept += 1
                        continue
                else:
                    logger.info(f"  Clearing missing asset: {ep.name}")
                    shot["asset_path"] = ""
                    shot["asset_fallback"] = ""
                    invalid_cleared += 1

            keywords = shot.get("keywords", shot.get("keywords_for_asset_search", []))
            if isinstance(keywords, str):
                keywords = keywords.split()
            if not keywords:
                shot_type = shot.get("shot_type", "")
                desc = shot.get("scene_description", "")
                keywords = [shot_type, desc] if shot_type else [desc]
            query = " ".join(str(k) for k in keywords[:5]) if keywords else ""
            if not query.strip():
                missing += 1
                continue

            try:
                results = searcher.search(query, top_k=5, asset_domain=asset_domain,
                                          library_type="production", strict_quality=strict_quality)
                if results:
                    # Phase 1.9.4: in strict mode, verify selected asset is clean
                    sel = results[0]
                    qf = set(sel.get("quality_flags", []))
                    STRICT_BLOCK = {"fitness", "gym", "workout", "train", "training",
                                    "muscle", "wrong_domain", "low_quality"}
                    if strict_quality and (qf & STRICT_BLOCK):
                        logger.warning(
                            f"  Shot#{shot.get('shot_id','?')}: no clean production asset, leaving shot missing"
                        )
                        shot["asset_path"] = ""
                        shot["asset_reason"] = "missing: no clean production asset"
                        missing += 1
                        continue
                    shot["asset_path"] = sel.get("file_path", "")
                    if len(results) > 1:
                        shot["asset_fallback"] = results[1].get("file_path", "")
                    backfilled += 1
                else:
                    if asset_domain:
                        logger.warning(f"  no valid {asset_domain} assets found for shot#{shot.get('shot_id','?')}")
                    missing += 1
            except Exception as e:
                logger.debug(f"  Search failed: {e}")
                missing += 1

    except ImportError:
        logger.warning("Asset searcher unavailable, skip --use-assets")
        return shots
    except Exception as e:
        logger.warning(f"Asset search failed: {e}")
        return shots

    logger.info(f"  Asset status: existing kept={existing_kept}, "
                f"invalid cleared={invalid_cleared}, backfilled={backfilled}, missing={missing}, "
                f"hard_subtitle_rejected={hs_rejected}{domain_info}")
    return shots


def _reject_hard_subtitle(shot: dict, file_path: str, policy: str) -> bool:
    """Phase 2.1.3: check if asset should be rejected due to hard_subtitle."""
    if policy != "reject":
        return False
    # Check clip_index for quality_flags
    try:
        import json
        ip = Path("assets/index/clip_index.json")
        if not ip.exists():
            return False
        idx = json.loads(ip.read_text("utf-8"))
        fp_norm = file_path.replace("\\", "/").lower()
        for rec in idx.get("records", []):
            if rec.get("asset_path", "").replace("\\", "/").lower() == fp_norm:
                qf = rec.get("quality_flags", [])
                if "hard_subtitle" in qf:
                    logger.info(f"  Rejecting hard_subtitle asset: {Path(file_path).name}")
                    shot["asset_reason"] = "rejected: hard_subtitle"
                    return True
                return False
    except Exception:
        pass
    return False
