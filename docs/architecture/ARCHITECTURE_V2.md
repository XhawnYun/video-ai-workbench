# 浩江一号 — V2 Architecture

## 1. Layered Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        ENTRY POINTS                             │
│  app.py (CLI)  │  src/ui/app.py (Web)  │  API (future)         │
└───────────────────────────┬─────────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────────┐
│                      AGENT LAYER (NEW)                          │
│                                                                 │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │Discovery │  │Creative  │  │Production│  │Analytics │       │
│  │  找 hotspot   │  连梗     │  │  剪辑    │  │  分析    │       │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘       │
│       │              │              │              │             │
│       └──────────────┴──────────────┴──────────────┘             │
│                      │ AgentMessage Bus                         │
└──────────────────────┼──────────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────────┐
│                    PIPELINE LAYER                               │
│  RewriteEngine → StoryboardBuilder → VideoAssembler            │
└──────────────────────┬──────────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────────┐
│                    INFRASTRUCTURE                               │
│  Crawler │ Publisher │ AssetLibrary │ LLM Client │ Database    │
└─────────────────────────────────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────────┐
│                    CORE (ZERO DEPS)                             │
│  Config │ Logging │ Data Schemas                               │
└─────────────────────────────────────────────────────────────────┘
```

## 2. Key Principles

1. **Agents own intelligence** — Discovery/Creative/Production each encapsulate LLM reasoning
2. **Pipeline owns execution** — Rewrite/Storyboard/Edit are deterministic workflows
3. **Data schemas are the contract** — All layers communicate through `data/schemas.py` types
4. **Infra is pluggable** — Crawler/LLM/Publisher can be swapped without touching agents

## 3. Agent Responsibilities

| Agent | 中文名 | Core Capability | Input | Output |
|---|---|---|---|---|
| DiscoveryAgent | 找热点 | Multi-platform trend monitoring + semantic clustering | Keywords, platforms | HotspotReport |
| CreativeAgent | 连梗 | Meme graph traversal + cross-domain remix | HotspotReport, MemeGraph | CreativeRemix list |
| ProductionAgent | 剪辑 | NL→editing command translation | Storyboard, style guide | EditingCommand list |
| AnalyticsAgent | 分析 | Video breakdown + viral scoring | Video file | AnalysisReport |

## 4. Directory Migration

```
BEFORE (V1)                          AFTER (V2)
────────────────────────────────────────────────────────────
src/analyzer/           →   agents/analytics/
src/rewriter/           →   pipeline/rewrite.py + pipeline/storyboard.py
src/editor/             →   agents/production/ + pipeline/editor.py
src/crawler/            →   infra/crawler/
src/publisher/          →   infra/publisher/
src/assets/             →   infra/assets/
src/ui/                 →   ui/                          (unchanged)
src/config.py           →   core/config.py
src/db.py               →   core/database.py
src/models.py           →   core/models.py               (SQLAlchemy only)
src/utils/logger.py     →   core/logging.py
src/rewriter/models.py  →   data/schemas.py              (dataclass only)
src/rewriter/data_models.py → data/schemas.py            (merged)
src/rewriter/model_adapter.py → data/adapters.py

DELETED:
  src/rewriter_backup_phase2/     — archive or delete
  src/rewriter/models_v2.py       — merged into data/schemas.py
  src/rewriter/*_v1_backup.py     — archive or delete
  fix_encoding.py                 → tools/fix_encoding.py
  fix_structure_parser.py         → tools/ (delete after migration)
  modify_phase0.py                → tools/ (delete after migration)
  test_*.py (root)                → tests/
```

## 5. Config Structure

```yaml
agents:
  discovery:
    platforms: [douyin, xiaohongshu]
    crawl_interval_min: 30
  creative:
    meme_graph_path: data/meme_graph.json
  production:
    engines: [jianying, moviepy]
  analytics:
    whisper_model: medium

llm:
  primary: claude        # claude | openai | ollama
  fallback: ollama

infra:
  crawler: {...}
  publisher: {...}
  assets: {...}
```

## 6. Migration Phases

| Phase | Scope | Risk |
|---|---|---|
| **Phase 1** (this PR) | Create new directory structure, `core/`, `agents/base.py`, `data/schemas.py`, `config.yaml` | LOW — additive only |
| **Phase 2** | Move `src/analyzer/` → `agents/analytics/` | MEDIUM — import paths change |
| **Phase 3** | Move `src/rewriter/` → `pipeline/`, `src/editor/` → `agents/production/` | MEDIUM |
| **Phase 4** | Move `src/crawler/`, `src/publisher/`, `src/assets/` → `infra/` | MEDIUM |
| **Phase 5** | Implement DiscoveryAgent, CreativeAgent with LLM integration | HIGH — new code |
| **Phase 6** | Delete `src/` legacy, update `app.py`, package for distribution | HIGH — cleanup |
