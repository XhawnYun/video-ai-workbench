"""
Rewrite Engine — V2 智能洗稿与分镜重构.

流水线:
    report.json → StructureParser → ViralReport
        → TextRewriter → RewriteOutput
        → StoryboardBuilder → Storyboard
        → AssetQueryGenerator → Storyboard (with assets)

Exports only from data_models (V2). V1 models.py and model_adapter.py are deprecated.
"""

# ── V2 Data Models ──
from .data_models import (
    AnalysisReport,
    AssetMatch,
    AssetQuery,
    PipelineContext,
    RewriteConfig,
    RewriteOutput,
    RewriteRequest,
    RewriteResult,
    ScriptSegment,
    ShotSpec,
    Storyboard,
    ViralHighlight,
    ViralReport,
)

# ── Core modules ──
from .structure_parser import StructureParser
from .text_rewrite import TextRewriter
from .storyboard import StoryboardBuilder, StoryboardRenderer, build_storyboard
from .asset_query import AssetQueryGenerator, search_and_backfill
from .script_gen import (
    ScriptGenerationPipeline,
    generate_storyboard,
    generate_storyboard_from_report_dict,
)
from .prompt_builder import PromptBuilder
from .templates import (
    ScriptTemplate, ShotPreset, FilterPreset, BGMRecommendation,
)
from .llm_client import get_llm_client

__all__ = [
    # data_models
    "AnalysisReport", "AssetMatch", "AssetQuery",
    "PipelineContext", "RewriteConfig", "RewriteOutput",
    "RewriteRequest", "RewriteResult",
    "ScriptSegment", "ShotSpec", "Storyboard",
    "ViralHighlight", "ViralReport",
    # modules
    "StructureParser", "TextRewriter",
    "StoryboardBuilder", "StoryboardRenderer", "build_storyboard",
    "AssetQueryGenerator", "search_and_backfill",
    "ScriptGenerationPipeline", "generate_storyboard",
    "generate_storyboard_from_report_dict",
    "PromptBuilder", "get_llm_client",
    "ScriptTemplate", "ShotPreset", "FilterPreset", "BGMRecommendation",
]
