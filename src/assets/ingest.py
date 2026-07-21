"""
Phase 2.0: Asset Ingest Center — automatic classification, quality check, routing.

Flow: probe → CLIP classify → quality flag → route → report → apply.
"""
import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Classification labels
# ═══════════════════════════════════════════════════════════════

DOMAIN_LABELS = [
    "short_drama.dialogue", "short_drama.conflict", "short_drama.reaction",
    "short_drama.stage", "short_drama.broll",
    "scenery.nature", "scenery.city", "scenery.landmark",
    "scenery.food", "scenery.people", "scenery.broll",
    "marketing.talking_head", "marketing.product", "marketing.broll",
    "fitness", "tutorial", "unknown",
]

QUALITY_LABELS = [
    "hard_subtitle", "watermark", "low_quality", "wrong_domain",
    "too_short", "too_long", "landscape", "no_audio",
]

# ═══════════════════════════════════════════════════════════════
# Routing table
# ═══════════════════════════════════════════════════════════════

ROUTING_TABLE = {
    "short_drama.dialogue":  ("production", "short_drama/dialogue"),
    "short_drama.conflict":  ("production", "short_drama/conflict"),
    "short_drama.reaction":  ("production", "short_drama/reaction"),
    "short_drama.stage":     ("production", "short_drama/stage"),
    "short_drama.broll":     ("production", "short_drama/broll"),
    "scenery.nature":        ("production", "scenery/nature"),
    "scenery.city":          ("production", "scenery/city"),
    "scenery.landmark":      ("production", "scenery/landmark"),
    "scenery.food":          ("production", "scenery/food"),
    "scenery.people":        ("production", "scenery/people"),
    "scenery.broll":         ("production", "scenery/broll"),
    "marketing.talking_head":("production", "marketing/talking_head"),
    "marketing.product":     ("production", "marketing/product"),
    "marketing.broll":       ("production", "marketing/broll"),
    "fitness":               ("rejected",  "wrong_domain"),
    "tutorial":              ("reference", "tutorial"),
    "unknown":               (None,        "inbox/needs_review"),
}

# Quality flags that force rejection
REJECT_FLAGS = {"fitness", "wrong_domain", "low_quality", "watermark"}


def probe_asset(file_path: str | Path) -> dict:
    """Probe basic media info using ffprobe."""
    fp = Path(file_path)
    info = {
        "file": str(fp),
        "file_name": fp.name,
        "file_size_mb": round(fp.stat().st_size / (1024 * 1024), 2) if fp.exists() else 0,
        "media_type": "unknown",
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "orientation": "unknown",
        "fps": 0.0,
        "has_audio": False,
    }
    if not fp.exists():
        return info

    ext = fp.suffix.lower()
    if ext in (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"):
        info["media_type"] = "video"
    elif ext in (".mp3", ".wav", ".aac", ".m4a", ".ogg", ".flac"):
        info["media_type"] = "audio"
    elif ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"):
        info["media_type"] = "image"
    else:
        return info

    try:
        import json as _json
        cmd = [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", str(fp)
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            return info
        data = _json.loads(result.stdout)

        fmt = data.get("format", {})
        info["duration"] = float(fmt.get("duration", 0))
        info["file_size_mb"] = round(float(fmt.get("size", 0)) / (1024 * 1024), 2)

        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                info["width"] = stream.get("width", 0)
                info["height"] = stream.get("height", 0)
                w, h = info["width"], info["height"]
                if w > 0 and h > 0:
                    info["orientation"] = "landscape" if w > h else "portrait" if h > w else "square"
                fps_str = stream.get("r_frame_rate", "0/1")
                if "/" in fps_str:
                    num, den = fps_str.split("/")
                    info["fps"] = round(float(num) / max(float(den), 1), 1)
            if stream.get("codec_type") == "audio":
                info["has_audio"] = True
    except Exception:
        pass
    return info


def classify_with_clip(file_path: str | Path, min_score: float = 0.20,
                       indexer=None, label_embs: dict | None = None) -> dict:
    """Classify asset using CLIP embeddings against domain labels.

    Args:
        file_path: Path to media file.
        min_score: Minimum confidence for a label to be accepted.
        indexer: Optional pre-loaded AssetIndexer (reused across batch).
        label_embs: Optional pre-computed label embeddings (reused across batch).
    """
    result = {
        "scores": {},
        "top_label": "unknown",
        "top_score": 0.0,
        "top_domain": "unknown",
        "top_category": "unknown",
    }
    try:
        import numpy as np

        # Reuse or create indexer
        if indexer is None:
            from .indexer import AssetIndexer
            indexer = AssetIndexer()

        fp = Path(file_path)
        if fp.suffix.lower() in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            emb = indexer.encode_video_frame(fp, time_sec=-1)
        elif fp.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
            emb = indexer.encode_image(fp)
        else:
            return result
        if emb is None:
            return result

        # Reuse or compute label embeddings
        if label_embs is None:
            label_embs = {}
            for label in DOMAIN_LABELS:
                label_embs[label] = indexer.encode_text(label)

        for label in DOMAIN_LABELS:
            label_emb = label_embs.get(label)
            if label_emb is None:
                continue
            sim = float(np.dot(emb, label_emb) /
                       (np.linalg.norm(emb) * np.linalg.norm(label_emb) + 1e-8))
            result["scores"][label] = round(sim, 4)

        if result["scores"]:
            best = max(result["scores"].items(), key=lambda x: x[1])
            result["top_label"] = best[0]
            result["top_score"] = best[1]
            if "." in best[0]:
                result["top_domain"], result["top_category"] = best[0].split(".", 1)
            else:
                result["top_domain"] = best[0]
                result["top_category"] = best[0]

            # Fall below min_score → unknown
            if result["top_score"] < min_score:
                result["top_label"] = "unknown"
                result["top_domain"] = "unknown"
                result["top_category"] = "unknown"
    except Exception as e:
        logger.debug(f"CLIP classify failed for {fp.name}: {e}")
    return result


def quality_flags(probe: dict, clip_result: dict) -> list[str]:
    """Determine quality flags from probe info and CLIP results."""
    flags = []
    w, h = probe["width"], probe["height"]
    dur = probe["duration"]

    if w > 0 and h > 0:
        if w > h:
            flags.append("landscape")
    if dur > 0:
        if dur < 2.0:
            flags.append("too_short")
        elif dur > 600:
            flags.append("too_long")
    if probe["media_type"] == "video" and not probe["has_audio"]:
        flags.append("no_audio")

    # Check CLIP quality labels via scores
    scores = clip_result.get("scores", {})
    hard_sub_score = scores.get("hard_subtitle", 0)
    if hard_sub_score > 0.18:
        flags.append("hard_subtitle")

    # Fitness/tutorial detection from CLIP
    fitness_score = max(scores.get("fitness", 0), scores.get("tutorial", 0))
    if fitness_score > 0.18 and clip_result.get("top_domain") in ("fitness", "tutorial"):
        flags.append("wrong_domain")

    # Low quality check
    if dur > 0 and dur < 1.5:
        flags.append("low_quality")
    if w > 0 and w < 360:
        flags.append("low_quality")

    # Deduplicate
    return list(set(flags))


def route_asset(classify_result: dict, flags: list[str],
                strict_quality: bool = True) -> dict:
    """Decide where to route the asset."""
    label = classify_result.get("top_label", "unknown")
    score = classify_result.get("top_score", 0)
    domain = classify_result.get("top_domain", "unknown")
    category = classify_result.get("top_category", "unknown")

    # Quality-forced rejection
    if strict_quality and REJECT_FLAGS & set(flags):
        for flag in sorted(REJECT_FLAGS & set(flags)):
            if flag == "wrong_domain":
                return {"library": "rejected", "subdir": "wrong_domain",
                        "decision": "reject", "reason": f"quality flag: {flag}"}
        return {"library": "rejected", "subdir": "low_quality",
                "decision": "reject", "reason": f"quality flags: {', '.join(sorted(REJECT_FLAGS & set(flags)))}"}

    route = ROUTING_TABLE.get(label)
    if route:
        lib, subdir = route
        if lib is None:
            return {"library": None, "subdir": subdir,
                    "decision": "needs_review", "reason": f"unknown classification (score={score:.3f})"}
        return {"library": lib, "subdir": subdir,
                "decision": lib, "reason": f"classified as {label} (score={score:.3f})"}

    return {"library": None, "subdir": "inbox/needs_review",
            "decision": "needs_review", "reason": f"no route for label={label}"}


def ingest_directory(from_dir: str | Path, dry_run: bool = True,
                     mode: str = "copy", target_library: str = "auto",
                     min_score: float = 0.25, strict_quality: bool = True,
                     write_report: bool = True) -> dict:
    """Phase 2.0: scan, classify, quality-check, and route assets from a directory.

    Returns a report dict with per-file decisions.
    """
    from_dir = Path(from_dir)
    if not from_dir.exists():
        return {"error": f"Directory not found: {from_dir}", "files": []}

    video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
    image_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

    files = []
    for ext in video_exts | image_exts:
        files.extend(from_dir.rglob(f"*{ext}"))
        files.extend(from_dir.rglob(f"*{ext.upper()}"))
    files = sorted(set(files))

    if not files:
        logger.info(f"No media files found in {from_dir}")
        return {"files": [], "total": 0, "dry_run": dry_run}

    logger.info(f"Ingesting {len(files)} files from {from_dir} (dry_run={dry_run})")
    report = {"files": [], "total": len(files), "dry_run": dry_run,
              "mode": mode, "stats": {"production": 0, "reference": 0,
                                       "rejected": 0, "needs_review": 0, "skipped": 0}}

    # Phase 2.0.1: load CLIP model once for the entire batch
    from .indexer import AssetIndexer
    logger.info("  Loading CLIP model (once for batch)...")
    shared_indexer = AssetIndexer()
    # Pre-compute label embeddings
    shared_label_embs = {}
    for label in DOMAIN_LABELS:
        shared_label_embs[label] = shared_indexer.encode_text(label)
    logger.info(f"  CLIP ready: {len(shared_label_embs)} label embeddings cached")

    for fp in files:
        logger.info(f"  Processing: {fp.name}")
        # 1. Probe
        probe = probe_asset(fp)
        # 2. CLIP classify (reuses shared model + label embeddings)
        clip = classify_with_clip(fp, min_score=min_score,
                                  indexer=shared_indexer,
                                  label_embs=shared_label_embs)
        # 3. Quality flags
        qf = quality_flags(probe, clip)
        # 4. Route
        route = route_asset(clip, qf, strict_quality=strict_quality)

        # Override library if specified
        if target_library != "auto" and route["decision"] not in ("reject", "needs_review"):
            route["library"] = target_library
            route["subdir"] = clip.get("top_category", "broll")

        # Build target path
        target_path = ""
        lib = route.get("library", "")
        sub = route.get("subdir", "")
        if lib and sub:
            target_path = f"assets/{lib}/{sub}/{fp.name}"
        elif lib:
            target_path = f"assets/{lib}/{fp.name}"
        elif sub:
            target_path = f"assets/{sub}/{fp.name}"
        else:
            target_path = f"assets/inbox/needs_review/{fp.name}"

        entry = {
            "file": str(fp),
            "file_name": fp.name,
            "media_type": probe["media_type"],
            "duration": round(probe["duration"], 1),
            "resolution": f"{probe['width']}x{probe['height']}" if probe["width"] else "?",
            "orientation": probe["orientation"],
            "suggested_domain": clip["top_domain"],
            "suggested_category": clip["top_category"],
            "confidence": clip["top_score"],
            "top_label": clip["top_label"],
            "quality_flags": qf,
            "decision": route["decision"],
            "reason": route["reason"],
            "target_path": target_path,
        }
        report["files"].append(entry)
        report["stats"][route["decision"]] = report["stats"].get(route["decision"], 0) + 1

        # Apply
        if not dry_run and route["decision"] not in ("needs_review",):
            target = Path(target_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                if mode == "move":
                    shutil.move(str(fp), str(target))
                else:
                    shutil.copy2(str(fp), str(target))
                logger.info(f"    -> {target_path} ({mode})")
            except Exception as e:
                logger.error(f"    Failed to {mode} {fp.name}: {e}")
                entry["decision"] = "skipped"
                entry["reason"] = f"{mode} failed: {e}"

    # Write report
    if write_report:
        report_path = Path("assets/index/ingest_report.json")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(f"Ingest report saved: {report_path}")

    return report


def print_ingest_report(report: dict):
    """Pretty-print an ingest report."""
    files = report.get("files", [])
    if not files:
        print("No files to ingest.")
        return

    dry = "[DRY-RUN] " if report.get("dry_run") else ""
    print(f"\n{dry}Ingest Report: {len(files)} files")
    print(f"  Mode: {report.get('mode', 'copy')}")
    stats = report.get("stats", {})
    print(f"  Stats: production={stats.get('production',0)} reference={stats.get('reference',0)} "
          f"rejected={stats.get('rejected',0)} needs_review={stats.get('needs_review',0)}")

    print(f"\n{'file':<35} {'domain':<14} {'cat':<14} {'conf':<7} {'decision':<12} {'flags'}")
    print("-" * 110)
    for e in files:
        flags_str = ",".join(e.get("quality_flags", [])) or "-"
        print(f"{e['file_name']:<35} {e['suggested_domain']:<14} {e['suggested_category']:<14} "
              f"{e['confidence']:<7.3f} {e['decision']:<12} {flags_str}")
