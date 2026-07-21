# Redundancy & Cleanup Report

> Scan date: 2026-06-23
> Total .py files in `src/`: 55
> Redundant / duplicate / dead files identified below.

## CRITICAL — Must Delete

| File | Reason | Action |
|---|---|---|
| `src/rewriter_backup_phase2/` (11 files) | Full backup of Phase 2 migration. Redundant with `src/rewriter/`. | **DELETE** entire directory |
| `src/rewriter/storyboard_v1_backup.py` | V1 backup of storyboard.py. Current storyboard.py is V1. | **DELETE** |
| `src/rewriter/structure_parser_v1_backup.py` | V1 backup of structure_parser.py. Current is V1. | **DELETE** |
| `src/rewriter/models_v2.py` | Merged into `data/schemas.py`. V2 classes now live there. | **DELETE** after schema migration |

## HIGH — Merge or Archive

| File | Reason | Action |
|---|---|---|
| `src/models.py` (SQLAlchemy) | Should be `core/models.py`. Current location is confusing (next to `src/rewriter/models.py`). | **MOVE** to `core/database.py` or `core/models.py` |
| `src/rewriter/models.py` (V1 dataclasses) | 4 V1 dataclass models. Superseded by `data/schemas.py`. | **MERGE** into `data/adapters.py`, keep as compat layer |
| `src/rewriter/data_models.py` | 12 V2 dataclass models + AnalysisReport. 1142 lines. Redundant with `data/schemas.py`. | **MERGE** into `data/schemas.py` |
| `src/rewriter/model_adapter.py` | V1↔V2 bridge. 637 lines. | **MOVE** to `data/adapters.py` |

## MEDIUM — Root-level clutter

| File | Reason | Action |
|---|---|---|
| `fix_encoding.py` | Utility script. Not part of production code. | **MOVE** to `tools/fix_encoding.py` |
| `fix_structure_parser.py` | Phase 2 migration script. One-shot use. | **MOVE** to `tools/` |
| `modify_phase0.py` | Phase 0 migration script. One-shot use. | **MOVE** to `tools/` |
| `test_crawler.py` | Root-level test. | **MOVE** to `tests/test_crawler.py` |
| `test_douyin.py` | Root-level test. | **MOVE** to `tests/test_douyin.py` |
| `test_downloader.py` | Root-level test. | **MOVE** to `tests/test_downloader.py` |
| `test_live_connection.py` | Root-level test. | **MOVE** to `tests/test_live_connection.py` |
| `test_models.py` | Root-level test. | **MOVE** to `tests/test_models.py` |

## LOW — Config cleanup

| File | Reason | Action |
|---|---|---|
| `config.yaml` (root) | Current config uses OmegaConf but lacks Agent section, LLM fallback chain, platform profiles. | **REPLACE** with expanded `config.yaml` (see below) |
| `src/config.py` | Good OmegaConf loader. Should move to `core/config.py`. | **MOVE** to `core/config.py` |

## Architecture Smells

| Smell | Location | Fix |
|---|---|---|
| `src/analyzer/` imports from `src/rewriter/` | `analyzer/run.py:28` imports `AnalysisReport` from `data_models` | Move `AnalysisReport` to `data/schemas.py` (already done) |
| V1/V2 dual models | `models.py` + `data_models.py` + `model_adapter.py` | Merge into `data/schemas.py` + `data/adapters.py` |
| Procedural CLI only | `run.py` has 12 `cmd_*` functions inline | Extract to `app.py` with subcommand modules |
| No Agent abstraction | All intelligence is procedural | Build `agents/base.py` + 4 Agent implementations |

## After-Cleanup File Count

```
BEFORE: 55 .py files in src/
AFTER:  ~35 .py files in core/ + agents/ + pipeline/ + data/ + infra/ + ui/
       5 root scripts consolidated to 1 (app.py)
       All tests in tests/
       All tools in tools/
       All backups deleted
```
