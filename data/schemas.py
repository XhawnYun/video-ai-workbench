"""
Unified data exchange schemas — Protocol classes and dataclasses.

All layers (agents, pipeline, UI, infra) import from here.
NO circular dependencies — this module imports NOTHING from sibling packages.

Schema categories:
    Hotspot   — trend discovery (找热点)
    Meme      — creative connection (连梗)
    Script    — rewritten copy (文案)
    Shot      — storyboard / editing plan (分镜)
    Asset     — media asset reference (素材)
    Platform  — publishing target (发布)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


# ═══════════════════════════════════════════════════════════════════════════
# Hotspot / Discovery
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class TrendSignal:
    """A single trending topic detected on a platform.

    Attributes:
        platform: Source platform ('douyin', 'xiaohongshu', 'kuaishou', 'bilibili').
        keyword: Core keyword/topic.
        heat_score: 0-100 trending score.
        growth_rate: Hour-over-hour growth rate.
        related_topics: Semantically related topics.
        sample_posts: URLs or IDs of representative posts.
        first_seen: When this trend was first detected.
    """

    platform: str
    keyword: str
    heat_score: float = 0.0
    growth_rate: float = 0.0
    related_topics: list[str] = field(default_factory=list)
    sample_posts: list[str] = field(default_factory=list)
    first_seen: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class HotspotReport:
    """Aggregated trend report from all monitored platforms.

    This is the primary output of the Discovery Agent.
    """

    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    trends: list[TrendSignal] = field(default_factory=list)
    cross_platform_topics: list[str] = field(default_factory=list)
    recommended_niches: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════
# Meme / Creative Connection
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class MemeNode:
    """A node in the meme knowledge graph.

    Attributes:
        id: Unique meme identifier.
        name: Meme name / catchphrase.
        category: '梗', '反转', 'BGM', '视觉模板', '话术'.
        popularity: 0-100 popularity score.
        source_videos: Reference video URLs/IDs.
        remix_rules: How this meme can be combined with others.
    """

    id: str
    name: str
    category: str = "梗"
    popularity: float = 0.0
    source_videos: list[str] = field(default_factory=list)
    remix_rules: list[str] = field(default_factory=list)


@dataclass
class CreativeRemix:
    """A cross-domain creative remix suggestion.

    Attributes:
        name: Remix name.
        source_memes: Input meme IDs that were combined.
        target_niche: Target content niche.
        hook_suggestion: Suggested opening hook.
        script_outline: 5-segment script outline.
        viral_potential: Estimated viral score 0-100.
    """

    name: str
    source_memes: list[str] = field(default_factory=list)
    target_niche: str = ""
    hook_suggestion: str = ""
    script_outline: list[str] = field(default_factory=list)
    viral_potential: float = 0.0


# ═══════════════════════════════════════════════════════════════════════════
# Script / Rewrite
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ScriptSegment:
    """A single segment of rewritten voiceover script.

    NOTE: Replaces V1 RewriteSegment and V2 ScriptSegment.
    This is the canonical definition — all adapters should target this.
    """

    index: int = 0
    text: str = ""
    duration_sec: float = 0.0
    segment_type: str = "hook"  # hook | pain_point | solution | social_proof | cta
    emotion: str = "neutral"
    keywords: list[str] = field(default_factory=list)


@dataclass
class RewriteOutput:
    """Output of the script rewrite stage."""

    title: str = ""
    hook: str = ""
    full_text: str = ""
    style: str = "口语化"
    segments: list[ScriptSegment] = field(default_factory=list)
    total_chars: int = 0
    rewrite_method: str = "rule_engine"
    speech_rate_chars_per_sec: float = 5.0
    metadata: dict[str, Any] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════
# Shot / Storyboard
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ShotSpec:
    """A single shot in the storyboard.

    NOTE: Canonical definition. Replaces V1 StoryboardScene and V2 ShotSpec.
    """

    shot_id: int = 0
    duration_sec: float = 2.0
    shot_type: str = "medium"        # close_up | medium | wide | product_show | text_overlay
    camera_motion: str = "static"    # static | zoom_in | zoom_out | pan | tracking | handheld
    composition: str = "center"      # center | rule_of_thirds | leading_lines
    scene_description: str = ""
    script_text: str = ""
    subtitle_text: str = ""
    emotion_target: str = "neutral"
    filter_preset: str = "natural"   # natural | warm_vivid | cool_moody | desaturated_film
    transition: str = "cut"          # cut | dissolve | wipe | zoom_blur
    asset_query: str = ""            # Search keywords for asset matching
    asset_path: str = ""             # Matched asset file path
    asset_fallback: str = ""
    audio_bgm: str = ""              # Background music path
    audio_sfx: str = ""              # Sound effect path


@dataclass
class Storyboard:
    """Complete storyboard — the production blueprint."""

    title: str = ""
    style: str = ""
    duration_total_sec: float = 0.0
    shot_count: int = 0
    shots: list[ShotSpec] = field(default_factory=list)
    global_bgm: str = ""
    platform: str = "douyin"         # Target platform
    metadata: dict[str, Any] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════
# Asset
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AssetRef:
    """Reference to a media asset in the library."""

    file_path: str
    media_type: str = ""             # video | image | audio
    duration_sec: float = 0.0
    resolution: str = ""
    tags: list[str] = field(default_factory=list)
    source: str = ""                 # crawler | local | manual
    score: float = 0.0               # Match score (for search results)


# ═══════════════════════════════════════════════════════════════════════════
# Platform / Publishing
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class PlatformProfile:
    """Platform-specific publishing parameters."""

    platform: str = "douyin"
    aspect_ratio: str = "9:16"
    max_duration_sec: float = 300.0
    optimal_duration_range: tuple[float, float] = (15.0, 60.0)
    subtitle_style: str = "pop_bold"
    hook_window_sec: float = 3.0
    recommended_tags: list[str] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════════════
# Pipeline Config
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class PipelineConfig:
    """Configuration for a single pipeline run."""

    nick: str = "科技数码"
    style: str = "口语化"
    platform: str = "douyin"
    target_duration_sec: float = 60.0
    use_llm: bool = True
    use_asset_search: bool = True
    llm_model: str = "claude-sonnet-4-6"
    temperature: float = 0.8
    max_variants: int = 3
    output_dir: str = "outputs/storyboards"
