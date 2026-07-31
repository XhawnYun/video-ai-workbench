"""
Phase 2.7: Video Understanding — timeline segmentation.

Builds a scene-level timeline from shot boundaries.
"""

from __future__ import annotations

from typing import Any


def build_timeline(shots: list[dict], total_dur: float) -> dict[str, Any]:
    """Segment shots into a higher-level scene timeline.

    Groups consecutive similar-type shots into scenes.
    """
    if not shots:
        return {"scenes": [], "total_duration": total_dur}

    scenes = []
    current_scene = {
        "scene_id": 1,
        "start_sec": shots[0].get("start_sec", 0),
        "end_sec": 0,
        "shot_count": 0,
        "dominant_shot_type": "",
    }
    types_in_scene: list[str] = []

    for shot in shots:
        st = shot.get("shot_type", "medium")
        current_scene["shot_count"] += 1
        current_scene["end_sec"] = max(current_scene["end_sec"], shot.get("end_sec", 0))
        types_in_scene.append(st)

        # Scene boundary: significant shot type change or > 10s
        scene_dur = current_scene["end_sec"] - current_scene["start_sec"]
        if scene_dur > 10 or (len(types_in_scene) >= 3 and len(set(types_in_scene[-3:])) > 1):
            from collections import Counter
            current_scene["dominant_shot_type"] = Counter(types_in_scene).most_common(1)[0][0]
            scenes.append(dict(current_scene))
            current_scene = {
                "scene_id": len(scenes) + 1,
                "start_sec": shot.get("end_sec", current_scene["end_sec"]),
                "end_sec": 0,
                "shot_count": 0,
            }
            types_in_scene = []

    # Final scene
    if current_scene["shot_count"] > 0:
        from collections import Counter
        current_scene["dominant_shot_type"] = (
            Counter(types_in_scene).most_common(1)[0][0] if types_in_scene else "medium"
        )
        scenes.append(dict(current_scene))

    return {
        "scenes": scenes,
        "total_scenes": len(scenes),
        "total_duration": total_dur,
    }
