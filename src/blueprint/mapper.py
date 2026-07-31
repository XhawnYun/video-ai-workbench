"""
Phase 2.4.1: Deterministic Script → Blueprint Slot Mapper.

Reads a script (JSON or plain text) and maps it onto Reference Blueprint
timeline slots. No LLM, no asset search, no video generation.

Algorithm:
  1. Parse script → ordered list of ScriptUnits
  2. Load blueprint timeline_slots
  3. Greedy forward: for each slot, fill with as many units as fit within capacity
  4. Calculate capacity ratios and quality metrics
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from loguru import logger

from .mapping_models import (
    MappedBlueprint,
    MappedSlot,
    MappingPolicy,
    MappingQuality,
    ScriptUnit,
    SourceScriptMeta,
)

# ═══════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════

DEFAULT_CHARS_PER_SECOND = 3.8  # Midpoint of recommended 3.5–4.0

# Chinese sentence-ending punctuation (strong splits)
STRONG_SPLIT = re.compile(r"[。！？；\n]")

# Weak split points — only used when a segment is too long
WEAK_SPLIT = re.compile(r"[，、]")

# Min characters before forcing a weak split
MAX_SEGMENT_CHARS = 30


# ═══════════════════════════════════════════════════════════════
# Script parsing
# ═══════════════════════════════════════════════════════════════

def parse_script(source: str | Path) -> tuple[str, list[dict], list[str]]:
    """Parse a script file into a title and list of segment dicts.

    Supports:
      - JSON with storyboard shots (narration_text / subtitle_text)
      - JSON with segments array
      - Plain text (.txt) — split on Chinese punctuation

    Returns:
        (title, segments, warnings)
        Each segment: {"text": str, "char_count": int, "source_evidence": [str]}
    """
    source = Path(source)
    if not source.exists():
        raise FileNotFoundError(f"Script file not found: {source}")

    raw = source.read_text(encoding="utf-8").strip()
    warnings: list[str] = []

    # ── JSON ──
    if source.suffix.lower() == ".json" or raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise ValueError(f"Invalid JSON in script file: {source}")

        title = data.get("title", "")

        # Case 1: storyboard-style — shots with narration_text
        shots = data.get("storyboard", data.get("shots", []))
        if shots and isinstance(shots, list):
            segments = []
            for s in shots:
                nar = s.get("narration_text", "") or s.get("subtitle_text", "") or s.get("text", "")
                role = s.get("beat_type", "") or "unknown"
                emotion = s.get("emotion_target", "") or "unknown"
                if nar:
                    segments.append({
                        "text": nar.strip(),
                        "semantic_role": role if role else "unknown",
                        "emotion": emotion if emotion else "unknown",
                        "source_evidence": [f"script.shots[].narration_text"],
                    })
            if segments:
                return title, segments, warnings
            warnings.append("JSON has shots array but no narration_text in any shot")

        # Case 2: segments array
        segs = data.get("segments", [])
        if segs and isinstance(segs, list):
            segments = []
            for seg in segs:
                txt = seg.get("text", "") or seg.get("narration_text", "") or seg.get("subtitle_text", "")
                if txt:
                    segments.append({
                        "text": txt.strip(),
                        "semantic_role": seg.get("role", seg.get("semantic_role", "unknown")),
                        "emotion": seg.get("emotion", "unknown"),
                        "source_evidence": ["script.segments"],
                    })
            return title, segments, warnings

        # Case 3: plain text field
        full_text = data.get("text", data.get("full_text", data.get("script", "")))
        if isinstance(full_text, str) and full_text.strip():
            return title, _split_text(full_text), warnings

        warnings.append("JSON parsed but no recognizable script structure (shots, segments, text)")
        return title, [], warnings

    # ── Plain text ──
    segments = _split_text(raw)
    return "", segments, warnings


def _split_text(text: str) -> list[dict]:
    """Split Chinese text into sentence-level segments using punctuation."""
    # Split on strong punctuation, keeping the delimiter with the sentence
    parts = []
    cursor = 0
    for m in STRONG_SPLIT.finditer(text):
        end = m.end()
        sentence = text[cursor:end].strip()
        if sentence:
            parts.append(sentence)
        cursor = end
    # Remainder after last punctuation
    remainder = text[cursor:].strip()
    if remainder:
        parts.append(remainder)

    # Further split long segments on weak punctuation
    result = []
    for part in parts:
        if len(part) <= MAX_SEGMENT_CHARS:
            result.append(part)
        else:
            sub_parts = _weak_split(part)
            result.extend(sub_parts)

    return [
        {"text": t, "semantic_role": "unknown", "emotion": "unknown",
         "source_evidence": ["script.txt punctuation split"]}
        for t in result if t
    ]


def _weak_split(text: str) -> list[str]:
    """Split an overly long segment on commas and other weak delimiters."""
    parts = []
    cursor = 0
    for m in WEAK_SPLIT.finditer(text):
        end = m.end()
        chunk = text[cursor:end].strip()
        if chunk:
            parts.append(chunk)
        cursor = end
    remainder = text[cursor:].strip()
    if remainder:
        parts.append(remainder)
    # If still too long (>40 chars), hard-split at character boundary
    final = []
    for p in parts:
        while len(p) > 40:
            # Find nearest weak split within 30-40 range
            split_at = 35
            for j in range(35, min(40, len(p))):
                if p[j] in "，、；：":
                    split_at = j + 1
                    break
            final.append(p[:split_at].strip())
            p = p[split_at:].strip()
        if p:
            final.append(p)
    return final


# ═══════════════════════════════════════════════════════════════
# Duration estimation
# ═══════════════════════════════════════════════════════════════

def resolve_chars_per_second(
    blueprint: dict,
    script_segments: list[dict],
    cli_override: float | None = None,
) -> tuple[float, str]:
    """Determine the chars_per_second rate for duration estimation.

    Priority:
      1. CLI override (--chars-per-second)
      2. Blueprint subtitle_blueprint.chars_per_second
      3. DEFAULT_CHARS_PER_SECOND

    Returns:
        (rate, source_description)
    """
    if cli_override is not None and cli_override > 0:
        return cli_override, f"CLI override (--chars-per-second {cli_override})"

    sub_bp = blueprint.get("subtitle_blueprint", {})
    cps = sub_bp.get("chars_per_second")
    if cps is not None and isinstance(cps, (int, float)) and cps > 0:
        return float(cps), f"blueprint.subtitle_blueprint.chars_per_second={cps}"

    return DEFAULT_CHARS_PER_SECOND, f"default ({DEFAULT_CHARS_PER_SECOND} chars/s)"


# ═══════════════════════════════════════════════════════════════
# Boundary-preserving mapping (Phase 2.8A)
# ═══════════════════════════════════════════════════════════════

def _map_preserve_boundaries(
    bp: dict,
    bp_id: str,
    slots_raw: list[dict],
    units: list[ScriptUnit],
    cps: float,
    cps_source: str,
    title: str,
    total_chars: int,
    script_path: Path,
    total_dur: float,
) -> MappedBlueprint:
    """1:1 mapping — each ScriptUnit → one TimelineSlot.  No text reflow."""
    if len(units) != len(slots_raw):
        raise ValueError(
            f"preserve_unit_boundaries=True requires unit_count == slot_count, "
            f"but unit_count={len(units)} slot_count={len(slots_raw)} "
            f"(blueprint={bp_id} script={script_path})"
        )

    mapped_slots: list[MappedSlot] = []
    warnings: list[str] = []
    total_narration_chars = 0

    for i, (slot_raw, unit) in enumerate(zip(slots_raw, units)):
        sid = slot_raw["slot_id"]
        dur = float(slot_raw["duration_sec"])
        capacity = round(dur * cps, 1)
        narration = unit.text   # ← 完整保留，不拼接不拆分
        slot_char_count = len(narration)
        total_narration_chars += slot_char_count

        cap_ratio = round(slot_char_count / capacity, 3) if capacity > 0 else 0.0

        # Capacity warning (non-blocking)
        if cap_ratio > 1.0:
            warnings.append(
                f"{sid}: capacity_ratio={cap_ratio:.2f} exceeds 1.0 — "
                f"narration ({slot_char_count} chars) > capacity ({capacity:.1f} chars "
                f"at {cps} chars/s over {dur}s)"
            )

        mapped_slots.append(MappedSlot(
            slot_id=sid,
            start_sec=slot_raw["start_sec"],
            end_sec=slot_raw["end_sec"],
            duration_sec=dur,
            source_unit_ids=[unit.unit_id],
            narration_text=narration,
            subtitle_text=narration,
            narration_char_count=slot_char_count,
            estimated_speech_duration_sec=round(slot_char_count / cps, 2) if cps > 0 else 0.0,
            slot_capacity_chars=capacity,
            capacity_ratio=cap_ratio,
            narrative_role=slot_raw.get("narrative_role", "unknown"),
            shot_type=slot_raw.get("shot_type", "unknown"),
            camera_motion=slot_raw.get("camera_motion", "unknown"),
            transition_in=slot_raw.get("transition_in", "unknown"),
            transition_out=slot_raw.get("transition_out", "unknown"),
            visual_function=slot_raw.get("visual_function", ""),
            audio_function=slot_raw.get("audio_function", ""),
            emotion_target=slot_raw.get("emotion_target", "unknown"),
            source_evidence=[
                f"blueprint.timeline_slots.{sid}",
                f"chars_per_second={cps} ({cps_source})",
                f"unit={unit.unit_id}",
                "preserve_unit_boundaries=True",
            ],
            confidence=0.85,
        ))

    # ── Quality metrics ──
    ratios = [s.capacity_ratio for s in mapped_slots]
    quality = MappingQuality(
        slots_with_narration=sum(1 for s in mapped_slots if s.narration_char_count > 0),
        empty_narration_slots=0,
        slots_over_capacity=sum(1 for r in ratios if r > 1.0),
        max_capacity_ratio=round(max(ratios), 3) if ratios else 0.0,
        avg_capacity_ratio=round(sum(ratios) / len(ratios), 3) if ratios else 0.0,
        total_narration_chars=total_narration_chars,
        total_script_chars=total_chars,
    )

    # ── cps source label ──
    if cps_source.startswith("CLI"):
        cps_source_label = "cli_override"
    elif "blueprint" in cps_source:
        cps_source_label = "blueprint"
    else:
        cps_source_label = "default"

    ALGORITHM_VERSION = "2.4.1.1"

    # ── Build result (deterministic ID includes mode marker) ──
    mapping_id = MappedBlueprint.generate_mapping_id(
        blueprint_id=bp_id,
        script_text="".join(u.text for u in units),
        chars_per_second=cps,
        duration_tolerance_sec=0.2,
        algorithm_version=ALGORITHM_VERSION,
    )
    # Append mode marker so same input in different modes produces distinct IDs
    mapping_id = mapping_id + "_pbu"

    return MappedBlueprint(
        mapping_id=mapping_id,
        source_blueprint_id=bp_id,
        source_script=SourceScriptMeta(
            path=str(script_path.resolve()),
            title=title,
            total_chars=total_chars,
            estimated_duration_sec=round(total_chars / cps, 1) if cps > 0 else 0.0,
        ),
        mapping_policy=MappingPolicy(
            target_duration_sec=total_dur,
            slot_count=len(slots_raw),
            chars_per_second=cps,
            chars_per_second_source=cps_source_label,
            mapper_algorithm_version=ALGORITHM_VERSION,
            source_evidence=[cps_source, "preserve_unit_boundaries=True"],
        ),
        script_units=list(units),
        mapped_slots=mapped_slots,
        unmapped_units=[],
        mapping_warnings=warnings,
        quality=quality,
    )


# ═══════════════════════════════════════════════════════════════
# Main mapper
# ═══════════════════════════════════════════════════════════════

def map_script_to_blueprint(
    blueprint_path: str | Path,
    script_path: str | Path,
    chars_per_second: float | None = None,
    *,
    preserve_unit_boundaries: bool = False,
) -> MappedBlueprint:
    """Map script content onto Reference Blueprint timeline slots.

    Args:
        blueprint_path: Path to Reference Blueprint JSON (2.4.0).
        script_path: Path to script JSON or TXT.
        chars_per_second: Override speech rate (None = auto-detect).
        preserve_unit_boundaries: If True, each ScriptUnit maps 1:1 to a
            TimelineSlot.  No text concatenation or re-splitting occurs.
            Units count must equal slots count.  Default False (legacy).

    Returns:
        MappedBlueprint with all slots populated and quality metrics computed.
    """
    blueprint_path = Path(blueprint_path)
    script_path = Path(script_path)

    # ── Load blueprint ──
    bp = json.loads(blueprint_path.read_text(encoding="utf-8"))
    bp_id = bp["blueprint_id"]
    slots_raw: list[dict] = bp.get("timeline_slots", [])
    total_dur = bp.get("source", {}).get("duration_sec", 0)
    warnings: list[str] = []

    if not slots_raw:
        raise ValueError("Blueprint has no timeline_slots — cannot map")

    # ── Parse script ──
    title, segments, parse_warnings = parse_script(script_path)
    warnings.extend(parse_warnings)
    script_text_concat = "".join(s.get("text", "") for s in segments)
    total_chars = sum(s.get("char_count", len(s.get("text", ""))) for s in segments)

    # ── Resolve chars_per_second ──
    cps, cps_source = resolve_chars_per_second(bp, segments, chars_per_second)

    # ── Build ScriptUnits ──
    units: list[ScriptUnit] = []
    for i, seg in enumerate(segments):
        txt = seg.get("text", "")
        cc = len(txt)
        units.append(ScriptUnit(
            unit_id=f"unit_{i + 1:03d}",
            text=txt,
            char_count=cc,
            estimated_duration_sec=round(cc / cps, 2),
            semantic_role=seg.get("semantic_role", "unknown"),
            emotion=seg.get("emotion", "unknown"),
            source_evidence=seg.get("source_evidence", []),
            confidence=0.8 if seg.get("semantic_role", "unknown") != "unknown" else 0.5,
        ))

    # ═══════════════════════════════════════════════════════════════
    # Boundary-preserving mode (Phase 2.8A)
    # ═══════════════════════════════════════════════════════════════
    if preserve_unit_boundaries:
        return _map_preserve_boundaries(
            bp, bp_id, slots_raw, units, cps, cps_source,
            title, total_chars, script_path, total_dur,
        )

    # ── Greedy forward mapping with accumulated capacity ──
    # Strategy: concatenate all script text, then distribute chunk-by-chunk
    # across slots. A slot may have empty narration if too small; a unit may
    # span multiple slots. Total capacity = sum(slot_duration × cps).

    all_text = "".join(u.text for u in units)
    total_capacity = sum(s["duration_sec"] * cps for s in slots_raw)

    mapped_slots: list[MappedSlot] = []
    cursor = 0  # position in all_text
    total_narration_chars = 0

    for slot_raw in slots_raw:
        sid = slot_raw["slot_id"]
        dur = float(slot_raw["duration_sec"])
        capacity = round(dur * cps, 1)

        slot_texts: list[str] = []
        slot_unit_ids: list[str] = []
        slot_char_count = 0

        if cursor < len(all_text):
            # How much text to assign to this slot.
            # Minimum capacity threshold: don't try to pack text into
            # slots smaller than 4 chars (avoids artificial high ratios).
            MIN_SLOT_CHARS = 2
            if capacity < MIN_SLOT_CHARS:
                chars_to_take = 0  # silent slot — text spills to next
            else:
                chars_to_take = min(max(0, round(capacity)), len(all_text) - cursor)

            if chars_to_take >= 1:
                # Find natural boundary near cursor + chars_to_take
                chunk_end = cursor + chars_to_take
                if chunk_end < len(all_text):
                    # Search backwards for punctuation boundary
                    search_start = min(chunk_end, len(all_text) - 1)
                    found = False
                    for j in range(search_start, max(cursor + 1, search_start - 8), -1):
                        if all_text[j - 1] in "。！？；，、：" if j > 0 else False:
                            chunk_end = j
                            found = True
                            break
                    if not found and chunk_end > cursor + 1:
                        # No punctuation found — take what fits at character boundary
                        chunk_end = min(cursor + chars_to_take, len(all_text))

                narration_chunk = all_text[cursor:chunk_end]
                slot_char_count = len(narration_chunk)
                slot_texts = [narration_chunk] if narration_chunk else []

                # Identify which units contributed to this chunk
                chunk_start_in_text = cursor
                unit_cursor = 0
                for u in units:
                    ulen = len(u.text)
                    u_end = unit_cursor + ulen
                    if unit_cursor < chunk_end and u_end > chunk_start_in_text:
                        slot_unit_ids.append(u.unit_id)
                    unit_cursor = u_end
                    if unit_cursor >= chunk_end:
                        break

                cursor = chunk_end
                total_narration_chars += slot_char_count

        # Build mapped slot
        narration = "".join(slot_texts)
        cap_ratio = round(slot_char_count / capacity, 3) if capacity > 0 else 0.0

        mapped_slots.append(MappedSlot(
            slot_id=sid,
            start_sec=slot_raw["start_sec"],
            end_sec=slot_raw["end_sec"],
            duration_sec=dur,
            source_unit_ids=slot_unit_ids,
            narration_text=narration,
            subtitle_text=narration,  # same as narration for subtitle
            narration_char_count=slot_char_count,
            estimated_speech_duration_sec=round(slot_char_count / cps, 2) if cps > 0 else 0.0,
            slot_capacity_chars=capacity,
            capacity_ratio=cap_ratio,
            narrative_role=slot_raw.get("narrative_role", "unknown"),
            shot_type=slot_raw.get("shot_type", "unknown"),
            camera_motion=slot_raw.get("camera_motion", "unknown"),
            transition_in=slot_raw.get("transition_in", "unknown"),
            transition_out=slot_raw.get("transition_out", "unknown"),
            visual_function=slot_raw.get("visual_function", ""),
            audio_function=slot_raw.get("audio_function", ""),
            emotion_target=slot_raw.get("emotion_target", "unknown"),
            source_evidence=[
                f"blueprint.timeline_slots.{sid}",
                f"chars_per_second={cps} ({cps_source})",
            ] + ([f"units={slot_unit_ids}"] if slot_unit_ids else []),
            confidence=0.85 if slot_unit_ids else 0.3,
        ))

    # ── Remaining text → unmapped units ──
    # Any unit whose text falls entirely after the cursor is unmapped
    unmapped: list[ScriptUnit] = []
    if cursor < len(all_text):
        unit_cursor = 0
        for u in units:
            u_end = unit_cursor + len(u.text)
            if unit_cursor >= cursor:
                # This unit is entirely unmapped
                unmapped.append(u)
            elif u_end > cursor:
                # Unit is partially mapped — the portion after cursor is unmapped
                remaining_text = all_text[cursor:u_end]
                if remaining_text.strip():
                    unmapped.append(ScriptUnit(
                        unit_id=u.unit_id,
                        text=remaining_text.strip(),
                        char_count=len(remaining_text.strip()),
                        estimated_duration_sec=round(len(remaining_text.strip()) / cps, 2),
                        semantic_role=u.semantic_role,
                        emotion=u.emotion,
                        source_evidence=u.source_evidence + ["partial — overflow from capacity limit"],
                        confidence=u.confidence,
                    ))
            unit_cursor = u_end

    # ── Warnings ──
    if len(mapped_slots) != len(slots_raw):
        warnings.append(f"mapped slots ({len(mapped_slots)}) != blueprint slots ({len(slots_raw)})")

    empty_slots = sum(1 for s in mapped_slots if s.narration_char_count == 0)
    if empty_slots > 0:
        warnings.append(f"{empty_slots} slots have empty narration")

    if unmapped:
        unmapped_chars = sum(u.char_count for u in unmapped)
        warnings.append(f"{len(unmapped)} units ({unmapped_chars} chars) could not be mapped — script too long")

    if total_chars == 0:
        warnings.append("script contains no text")

    # Beat guidance
    beats = bp.get("story_beats", [])
    if len(beats) <= 1:
        warnings.append("beat guidance limited — only 1 story beat in blueprint, relying on timeline_slots for mapping")

    # Capacity warnings
    over_cap = [s for s in mapped_slots if s.capacity_ratio > 1.0]
    for s in over_cap:
        if s.capacity_ratio > 1.15:
            warnings.append(f"{s.slot_id}: capacity_ratio={s.capacity_ratio:.2f} exceeds 1.15")
        elif s.capacity_ratio > 1.0:
            warnings.append(f"{s.slot_id}: capacity_ratio={s.capacity_ratio:.2f} exceeds 1.0 (WARN)")

    # ── Quality metrics ──
    ratios = [s.capacity_ratio for s in mapped_slots]
    quality = MappingQuality(
        slots_with_narration=sum(1 for s in mapped_slots if s.narration_char_count > 0),
        empty_narration_slots=empty_slots,
        slots_over_capacity=sum(1 for r in ratios if r > 1.0),
        max_capacity_ratio=round(max(ratios), 3) if ratios else 0.0,
        avg_capacity_ratio=round(sum(ratios) / len(ratios), 3) if ratios else 0.0,
        total_narration_chars=total_narration_chars,
        total_script_chars=total_chars,
    )

    # ── Determine cps source label ──
    if chars_per_second is not None:
        cps_source_label = "cli_override"
    elif bp.get("subtitle_blueprint", {}).get("chars_per_second"):
        cps_source_label = "blueprint"
    else:
        cps_source_label = "default"

    ALGORITHM_VERSION = "2.4.1.1"

    # ── Build result ──
    mapping_id = MappedBlueprint.generate_mapping_id(
        blueprint_id=bp_id,
        script_text=script_text_concat,
        chars_per_second=cps,
        duration_tolerance_sec=0.2,
        algorithm_version=ALGORITHM_VERSION,
    )

    result = MappedBlueprint(
        mapping_id=mapping_id,
        source_blueprint_id=bp_id,
        source_script=SourceScriptMeta(
            path=str(script_path.resolve()),
            title=title,
            total_chars=total_chars,
            estimated_duration_sec=round(total_chars / cps, 1) if cps > 0 else 0.0,
        ),
        mapping_policy=MappingPolicy(
            target_duration_sec=total_dur,
            slot_count=len(slots_raw),
            chars_per_second=cps,
            chars_per_second_source=cps_source_label,
            mapper_algorithm_version=ALGORITHM_VERSION,
            source_evidence=[cps_source],
        ),
        script_units=units,
        mapped_slots=mapped_slots,
        unmapped_units=unmapped,
        mapping_warnings=warnings,
        quality=quality,
    )

    logger.info(
        f"Mapping complete: {mapping_id} "
        f"(units={len(units)}, slots={len(mapped_slots)}, "
        f"unmapped={len(unmapped)}, warnings={len(warnings)})"
    )
    return result


def _find_split_position(text: str, max_chars: int) -> int:
    """Find the best semantic boundary within max_chars for splitting text.

    Prefers: punctuation > space > character boundary.
    Returns 0 if no good split point (should not split).
    """
    if max_chars >= len(text):
        return len(text)
    if max_chars < 2:
        return 0

    # Search backwards from max_chars for a natural boundary
    search_start = min(max_chars, len(text) - 1)
    for i in range(search_start, max(0, max_chars - 15), -1):
        ch = text[i]
        if ch in "。！？；，、：":
            return i + 1  # include the punctuation
        if ch in " 　":
            return i

    # No natural boundary — don't split mid-word
    return 0
