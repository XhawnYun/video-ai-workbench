"""
Rewrite Engine（爆款重写引擎） — 模块 4：智能洗稿与分镜重构。

## 流水线架构

    report.json (from src.analyzer)
        │
        ▼
    structure_parser  →  爆点提取  →  list[ExplosivePoint]
        │
        ▼
    text_rewrite      →  脚本重写  →  RewriteResult.segments
        │
        ▼
    storyboard        →  自动分镜  →  RewriteResult.storyboard
        │
        ▼
    asset_query       →  素材搜索  →  StoryboardScene.asset_query
        │
        ▼
    storyboard.json   ←  RewriteResult.save()

## 模块索引

| 模块              | 职责                          | 核心类/函数                    |
|-------------------|-------------------------------|-------------------------------|
| models.py         | 全部 dataclass 数据模型        | ExplosivePoint, RewriteSegment, StoryboardScene, RewriteResult |
| structure_parser.py | 从 report 提取 8 类爆款基因  | StructureParser, extract_explosive_points() |
| prompt_builder.py | 构建 LLM prompt               | PromptBuilder, build_rewrite_prompt() |
| templates.py      | 文案/分镜/滤镜/BGM 模板库     | ScriptTemplate, ShotPreset, FilterPreset |
| text_rewrite.py   | LLM 文案改写引擎              | TextRewriter |
| storyboard.py     | 分镜表构建 + HTML/JSON 渲染   | StoryboardBuilder, StoryboardRenderer |
| asset_query.py    | 素材搜索关键词生成 + 回填     | AssetQueryGenerator, search_and_backfill() |
| script_gen.py     | 端到端流水线编排 + CLI        | ScriptGenerationPipeline |
| llm_client.py     | LLM 后端封装                  | get_llm_client(), FallbackLLMClient |

## 使用示例

```python
from src.rewriter import StructureParser

parser = StructureParser()
points = parser.parse_file("outputs/reports/vid001_report.json")
for p in points:
    print(f"[{p.type}] {p.score:.2f} — {p.evidence}")
```
"""

# ═══════════════════════════════════════════════════════════════════════════
# 顶层导出
# ═══════════════════════════════════════════════════════════════════════════

# ── 数据模型 ──
from .models import (
    ExplosivePoint,
    RewriteSegment,
    StoryboardScene,
    RewriteResult,
)

# ── 爆点提取 ──
from .structure_parser import (
    StructureParser,
    extract_explosive_points,
)

# ── 模板库 ──
from .templates import (
    ScriptTemplate,
    ShotPreset,
    FilterPreset,
    BGMRecommendation,
    PlatformParams,
    get_script_templates,
    get_shot_preset,
    get_filter_preset,
    get_bgm_for_mood,
    get_sfx_for_emotion,
    apply_synonym_rewrite,
    BUILTIN_SCRIPT_TEMPLATES,
    BUILTIN_SHOT_PRESETS,
    BUILTIN_FILTER_PRESETS,
)

# ── LLM 客户端 ──
from .llm_client import (
    generate,
    get_llm_client,
    LLMClient,
    FallbackLLMClient,
)


__all__ = [
    # models
    "ExplosivePoint", "RewriteSegment", "StoryboardScene", "RewriteResult",
    # structure_parser
    "StructureParser", "extract_explosive_points",
    # templates
    "ScriptTemplate", "ShotPreset", "FilterPreset", "BGMRecommendation",
    "PlatformParams",
    "get_script_templates", "get_shot_preset", "get_filter_preset",
    "get_bgm_for_mood", "get_sfx_for_emotion", "apply_synonym_rewrite",
    "BUILTIN_SCRIPT_TEMPLATES", "BUILTIN_SHOT_PRESETS", "BUILTIN_FILTER_PRESETS",
    # llm_client
    "generate", "get_llm_client", "LLMClient", "FallbackLLMClient",
]
