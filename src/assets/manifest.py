
# ═══════════════════════════════════════════════════════════════
# Phase 1.7: Asset Manifest (JSON sidecar)
# ═══════════════════════════════════════════════════════════════

def write_asset_manifest(manifest_path: str = "assets/index/asset_manifest.json") -> dict:
    """Write current asset metadata to JSON sidecar."""
    import json
    from pathlib import Path
    from src.db import get_session
    from src.models import Asset
    s = get_session()
    assets = s.query(Asset).all()
    records = []
    for a in assets:
        lib_type = "unknown"
        for t in (a.tags or []):
            if t.startswith("lib:"):
                lib_type = t[4:]
                break
        records.append({
            "id": a.id,
            "file_path": a.file_path,
            "media_type": a.media_type,
            "duration_sec": a.duration_sec,
            "resolution": a.resolution,
            "tags": a.tags,
            "scene_category": a.scene_category,
            "library_type": lib_type,
            "license_status": "unknown",
            "source_url": "",
            "source_platform": "",
            "usage_allowed": lib_type == "production",
        })
    s.close()
    mp = Path(manifest_path)
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps({"assets": records, "total": len(records)}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"path": str(mp), "total": len(records)}

