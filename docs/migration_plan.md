# Migration Plan: V1 → V2

> Generated: 2026-06-16
> Based on static analysis of all `src/rewriter/*.py` files.
> **No files modified** — this is a read-only analysis.

---

## 1. Function Signature Inventory

### 1.1 `StructureParser.parse()`

| Aspect | V1 (Current) | V2 (Expected by script_gen.py) |
|---|---|---|
| **File** | `structure_parser.py:145` | *(same file, signature change)* |
| **Signature** | `def parse(self, report: dict[str, Any]) -> list[ExplosivePoint]:` | `def parse(self, report: dict[str, Any]) -> ViralReport:` |
| **Call site** | — | `script_gen.py:230` `self.parser.parse(report)` |
| **Consumer** | — | `script_gen.py:232` `viral_report.highlights` |
| **Consumer** | — | `script_gen.py:233` `viral_report.overall_viral_score` |
| **Consumer** | — | `script_gen.py:456` `viral_report.to_dict()` |
| **Change needed** | Return `ViralReport(highlights=points)` wrapping the existing `list[ExplosivePoint]` | — |

### 1.2 `extract_explosive_points()` → `extract_viral_highlights()`

| Aspect | V1 (Current) | V2 (Expected) |
|---|---|---|
| **File** | `structure_parser.py:1031` | *(same file)* |
| **Signature** | `def extract_explosive_points(report: dict[str, Any] \| str \| Path) -> list[ExplosivePoint]:` | `def extract_viral_highlights(report) -> ViralReport:` |
| **Import site** | — | `script_gen.py:51` `from .structure_parser import extract_viral_highlights` |
| **Change needed** | Rename function + change return type | — |

### 1.3 `TextRewriter.rewrite()`

| Aspect | V1 (Current) | V2 (Expected) |
|---|---|---|
| **File** | `text_rewrite.py:431` | *(same file)* |
| **Signature** | `def rewrite(self, report: dict[str, Any]) -> RewriteResult:` | `def rewrite(self, viral_report: ViralReport, llm_client=..., original_text="") -> RewriteOutput:` |
| **Call site** | — | `script_gen.py:195` (via stage2_rewrite) |
| **Consumer** | — | `script_gen.py:264` `output.total_chars` |
| **Change needed** | Accept `ViralReport` instead of `report dict`; return `RewriteOutput` instead of `RewriteResult`; extract `original_text` from `viral_report` internally | — |

### 1.4 `rewrite_report()` → `rewrite_viral_report()`

| Aspect | V1 (Current) | V2 (Expected) |
|---|---|---|
| **File** | `text_rewrite.py:1404` | *(same file)* |
| **Signature** | `def rewrite_report(report: dict[str, Any], use_llm: bool = False) -> RewriteResult:` | `def rewrite_viral_report(viral_report: ViralReport, config=..., llm_client=...) -> RewriteOutput:` |
| **Import site** | — | `script_gen.py:53` `from .text_rewrite import rewrite_viral_report` |
| **Change needed** | Rename + new parameter types + new return type | — |

### 1.5 `StoryboardBuilder.build()`

| Aspect | V1 (Current) | V2 (Expected) |
|---|---|---|
| **File** | `storyboard.py:227` | *(same file)* |
| **Signature** | `def build(self, segments: list[RewriteSegment]) -> list[StoryboardScene]:` | `def build(self, viral_report: ViralReport, rewrite_output: RewriteOutput) -> Storyboard:` |
| **Call site** | — | `script_gen.py:199` (via stage3_storyboard) |
| **Consumer** | — | `script_gen.py:297-299` `storyboard.shot_count`, `.duration_total_sec` |
| **Change needed** | Accept 2 new params; iterate `rewrite_output.segments` (type `ScriptSegment`) not `RewriteSegment`; return `Storyboard` object not `list[StoryboardScene]` | — |

### 1.6 `build_storyboard_scenes()` → `build_storyboard()`

| Aspect | V1 (Current) | V2 (Expected) |
|---|---|---|
| **File** | `storyboard.py:819` | *(same file)* |
| **Signature** | `def build_storyboard_scenes(segments: list[RewriteSegment]) -> list[StoryboardScene]:` | `def build_storyboard(viral_report: ViralReport, rewrite_output: RewriteOutput) -> Storyboard:` |
| **Import site** | — | `script_gen.py:54` `from .storyboard import build_storyboard` |
| **Change needed** | Rename + new signature | — |

### 1.7 `_generate_segments()` (text_rewrite.py)

| Aspect | V1 (Current) | V2 Migration |
|---|---|---|
| **File** | `text_rewrite.py:852` | — |
| **Signature** | `def _generate_segments(self, report, ctx, features) -> list[RewriteSegment]:` | Should return `list[ScriptSegment]` |
| **Constructor at L913** | `RewriteSegment(index=i, start=..., end=..., original_text=..., rewritten_text=..., emotion=..., purpose=...)` | → `ScriptSegment(text=..., duration_sec=..., segment_type=..., keywords=...)` |
| **Field mapping** | `index` → *(delete)*, `start` → *(delete)*, `end` → *(delete)*, `original_text` → *(delete)*, `rewritten_text` → `text`, `emotion` → *(delete)*, `purpose` → `segment_type` | + `keywords` (new) |

### 1.8 `_generate_storyboard()` (text_rewrite.py)

| Aspect | V1 (Current) | V2 Migration |
|---|---|---|
| **File** | `text_rewrite.py:1224` | — |
| **Signature** | `def _generate_storyboard(self, segments: list[RewriteSegment], ctx) -> list[StoryboardScene]:` | Should accept `list[ScriptSegment]`, return `list[ShotSpec]` |
| **Constructor at L1264** | `StoryboardScene(scene_id=seg.index + 1, duration=seg.duration, ...)` | → `ShotSpec(shot_id=..., duration_sec=..., ...)` |
| **Field mapping** | `scene_id` → `shot_id`, `duration` → `duration_sec`, `camera_movement` → `camera_motion`, `emotion` → `emotion_target`, `asset_query: str` → `keywords_for_asset_search: list[str]`, `subtitle` → *(delete)* | + `asset_path`, `asset_fallback`, `scene_description`, `color_temp`, `composition` |

### 1.9 `StoryboardBuilder._build_scene()`

| Aspect | V1 (Current) | V2 Migration |
|---|---|---|
| **File** | `storyboard.py:358` | — |
| **Signature** | `def _build_scene(self, segment: RewriteSegment, scene_id: int) -> StoryboardScene:` | `def _build_scene(self, segment: ScriptSegment, shot_id: int) -> ShotSpec:` |
| **Arguments** | `segment` type: `RewriteSegment` | → `ScriptSegment` |
| **Return** | `StoryboardScene` | → `ShotSpec` |

### 1.10 `AssetQueryGenerator` methods (no change)

| Aspect | V2 (Current) | Status |
|---|---|---|
| **File** | `asset_query.py` | — |
| `generate_queries(shots: list[ShotSpec]) -> list[AssetQuery]` | `:123` | ✅ Signature correct for V2 |
| `generate_for_storyboard(storyboard: Storyboard) -> list[AssetQuery]` | `:143` | ✅ |
| `search_all(queries: list[AssetQuery]) -> list[list[AssetMatch]]` | `:156` | ✅ |
| `backfill_assets(shots: list[ShotSpec], matches) -> list[ShotSpec]` | `:213` | ✅ |
| `_build_query(shot: ShotSpec) -> AssetQuery` | `:240` | ✅ |
| `search_and_backfill(storyboard: Storyboard) -> Storyboard` | `:376` | ✅ |

> **Note**: `asset_query.py` 的函数签名已匹配 V2 期望。唯一问题是 import 指向 `models.py` (V1) 而非 `models_v2.py`。

---

## 2. Complete Rename Map

### Class Renames

| V1 Class | V2 Class | Affected Files |
|---|---|---|
| `ExplosivePoint` | `ViralHighlight` | `structure_parser.py`, `prompt_builder.py`, `text_rewrite.py`, `__init__.py` |
| `RewriteSegment` | `ScriptSegment` | `text_rewrite.py`, `storyboard.py` |
| `StoryboardScene` | `ShotSpec` | `text_rewrite.py`, `storyboard.py` |
| *(none)* → `RewriteConfig` | *(new)* | `script_gen.py` |
| *(none)* → `PipelineContext` | *(new)* | `script_gen.py` |
| *(none)* → `ViralReport` | *(new)* | `script_gen.py`, `structure_parser.py` |
| *(none)* → `RewriteOutput` | *(new)* | `script_gen.py`, `text_rewrite.py` |
| *(none)* → `Storyboard` (container) | *(new)* | `script_gen.py`, `storyboard.py`, `asset_query.py` |

### Field Renames

| V1 Field | V2 Field | Owner Class |
|---|---|---|
| `rewritten_text` | `text` | RewriteSegment → ScriptSegment |
| `purpose` | `segment_type` | RewriteSegment → ScriptSegment |
| *(delete)* `index`, `start`, `end`, `original_text`, `emotion` | — | RewriteSegment |
| — | `keywords`, `duration_sec` (new) | ScriptSegment |
| `scene_id` | `shot_id` | StoryboardScene → ShotSpec |
| `duration` | `duration_sec` | StoryboardScene → ShotSpec |
| `camera_movement` | `camera_motion` | StoryboardScene → ShotSpec |
| `emotion` | `emotion_target` | StoryboardScene → ShotSpec |
| `asset_query: str` | `keywords_for_asset_search: list[str]` | StoryboardScene → ShotSpec |
| *(delete)* `subtitle` | — | StoryboardScene |
| — | `asset_path`, `asset_fallback`, `scene_description`, `color_temp`, `composition` (new) | ShotSpec |

### Function Renames

| V1 Function | V2 Function | Module |
|---|---|---|
| `extract_explosive_points()` | `extract_viral_highlights()` | `structure_parser.py` |
| `rewrite_report()` | `rewrite_viral_report()` | `text_rewrite.py` |
| `build_storyboard_scenes()` | `build_storyboard()` | `storyboard.py` |

### Function Signature Changes

| Function | V1 Param | V2 Param | Module |
|---|---|---|---|
| `TextRewriter.rewrite()` | `report: dict` | `viral_report: ViralReport` | `text_rewrite.py` |
| `StoryboardBuilder.build()` | `segments: list[RewriteSegment]` | `viral_report: ViralReport, rewrite_output: RewriteOutput` | `storyboard.py` |
| `StructureParser.parse()` | *(returns list)* | *(returns ViralReport)* | `structure_parser.py` |
| `_generate_segments()` | *(returns list[RewriteSegment])* | *(returns list[ScriptSegment])* | `text_rewrite.py` |
| `_generate_storyboard()` | *(returns list[StoryboardScene])* | *(returns list[ShotSpec])* | `text_rewrite.py` |
| `_build_scene()` | `segment: RewriteSegment` | `segment: ScriptSegment` | `storyboard.py` |

---

## 3. File-by-File Migration Checklist

### `structure_parser.py` (V1 → V2)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | `from .models import ExplosivePoint` → `from .models_v2 import ViralHighlight, ViralReport` | P0 | Import break |
| 2 | All `ExplosivePoint(...)` → `ViralHighlight(...)` | P0 | 23 constructor sites |
| 3 | All `list[ExplosivePoint]` → `list[ViralHighlight]` | P0 | 8 type annotations |
| 4 | Rename `extract_explosive_points` → `extract_viral_highlights` | P1 | 1 function |
| 5 | `parse()` return → wrap in `ViralReport(highlights=points, overall_viral_score=...)` | P0 | Return type |
| 6 | Infer `overall_viral_score` from `viral_factors.overall_score` in report | P0 | New field |

### `prompt_builder.py` (V1 → V2)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | `from .models import ExplosivePoint` → `from .models_v2 import ExplosivePoint` (or `ViralHighlight`) | P0 | Import break |
| 2 | All `list[ExplosivePoint]` → `list[ViralHighlight]` | P1 | 5 type annotations |
| 3 | All `ExplosivePoint(...)` → `ViralHighlight(...)` (in `__main__` test block) | P2 | 16 constructor sites |
| 4 | `build()` parameter: add optional `ViralReport` as alternative input | P2 | New feature |

### `text_rewrite.py` (V1 → V2)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | `from .models import ExplosivePoint, RewriteResult, RewriteSegment, StoryboardScene` → `from .models_v2 import ViralHighlight, RewriteResult, ScriptSegment, ShotSpec, RewriteOutput, Storyboard` | P0 | Complete import rewrite |
| 2 | `RewriteSegment(...)` → `ScriptSegment(text=..., duration_sec=..., segment_type=..., keywords=...)` | P0 | L913 constructor |
| 3 | All `list[RewriteSegment]` → `list[ScriptSegment]` | P0 | 5 type annotations |
| 4 | `StoryboardScene(...)` → `ShotSpec(shot_id=..., duration_sec=..., shot_type=..., camera_motion=..., emotion_target=..., keywords_for_asset_search=..., ...)` | P0 | L1264 constructor |
| 5 | All `list[StoryboardScene]` → `list[ShotSpec]` | P0 | 3 type annotations |
| 6 | `seg.rewritten_text` → `seg.text` (all occurrences) | P0 | ~10 access sites |
| 7 | `seg.purpose` → `seg.segment_type` | P0 | ~8 access sites |
| 8 | `seg.index` → delete (calculate from loop counter) | P0 | L1265 |
| 9 | `seg.duration` → `seg.duration_sec` | P0 | L1266 |
| 10 | `seg.emotion` → delete (not in ScriptSegment) or use context | P0 | ~5 access sites |
| 11 | `sc.camera_movement` → `sc.camera_motion` | P1 | L1270 |
| 12 | `sc.emotion` → `sc.emotion_target` | P1 | L1271 |
| 13 | `rewrite()` signature: `report: dict` → `viral_report: ViralReport` | P0 | L431 |
| 14 | `rewrite()` return type: `RewriteResult` → `RewriteOutput` | P0 | L431 |
| 15 | Rename `rewrite_report` → `rewrite_viral_report` | P1 | L1404 |
| 16 | `rewrite_viral_report()` signature: accept `ViralReport`, return `RewriteOutput` | P1 | L1404 |
| 17 | `_assemble_result()`: construct `RewriteOutput` instead of `RewriteResult` (or keep both) | P0 | L1144 |

### `storyboard.py` (V1 → V2)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | `from .models import RewriteSegment, StoryboardScene` → `from .models_v2 import ScriptSegment, ShotSpec, Storyboard` | P0 | Import rewrite |
| 2 | All `RewriteSegment` → `ScriptSegment` | P0 | ~30 type annotations + access sites |
| 3 | All `StoryboardScene` → `ShotSpec` | P0 | ~10 type annotations + constructor |
| 4 | `seg.rewritten_text` → `seg.text` | P0 | ~10 access sites |
| 5 | `seg.purpose` → `seg.segment_type` | P0 | ~15 access sites |
| 6 | `seg.duration` → `seg.duration_sec` | P0 | ~5 access sites |
| 7 | `seg.emotion` → delete or map to `seg.emotion_target` (ShotSpec) | P0 | ~8 access sites |
| 8 | `sc.camera_movement` → `sc.camera_motion` | P0 | ~5 access sites |
| 9 | `sc.emotion` → `sc.emotion_target` | P0 | ~3 access sites |
| 10 | `sc.scene_id` → `sc.shot_id` | P0 | ~3 access sites |
| 11 | `sc.duration` → `sc.duration_sec` | P0 | ~2 access sites |
| 12 | `sc.subtitle` → delete (V2 ShotSpec 无此字段) | P1 | ~3 access sites |
| 13 | `sc.asset_query: str` → `sc.keywords_for_asset_search: list[str]` | P1 | ~2 access sites |
| 14 | `build()` → accept `viral_report: ViralReport, rewrite_output: RewriteOutput` | P0 | L227 |
| 15 | `build()` return: `list[ShotSpec]` → `Storyboard(shots=scenes, ...)` | P0 | L227 |
| 16 | Rename `build_storyboard_scenes` → `build_storyboard` | P1 | L819 |
| 17 | Add `StoryboardRenderer` class (script_gen.py:353 expects it) | P0 | New class |
| 18 | `StoryboardRenderer.__init__(output_dir)` | P0 | Constructor |
| 19 | `StoryboardRenderer.save_all(storyboard, name) -> dict[str, str]` | P0 | Method |

### `asset_query.py` (V2/半升级 → 完全 V2)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | `from .models import AssetMatch, AssetQuery, ShotSpec, Storyboard` → `from .models_v2 import AssetMatch, AssetQuery, ShotSpec, Storyboard` | P0 | Import path fix only |
| 2 | *(No field renames needed — asset_query.py already uses V2 field names)* | — | 0 changes |
| 3 | *(No function signature changes needed)* | — | 0 changes |

### `script_gen.py` (V2 — 修复 import)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | `from .models import (...)` → `from .models_v2 import (RewriteConfig, PipelineContext, ViralReport, RewriteOutput, Storyboard, AssetQuery, AssetMatch, RewriteRequest, RewriteResult)` | P0 | Complete import rewrite |
| 2 | `from .structure_parser import extract_viral_highlights` — already correct (after structure_parser rename) | P0 | Verified after P1 rename |
| 3 | `from .text_rewrite import rewrite_viral_report` — already correct (after text_rewrite rename) | P0 | Verified after P1 rename |
| 4 | `from .storyboard import build_storyboard` — already correct (after storyboard rename) | P0 | Verified after P1 rename |
| 5 | `from .storyboard import StoryboardRenderer` — need to add class to storyboard.py | P0 | New class |

### `__init__.py` (V1 → V2 coexistence)

| # | Change | Priority | Impact |
|---|---|---|---|
| 1 | Option A: Replace all V1 exports with V2 | P0 | Breaking for V1 consumers |
| 2 | Option B: Export both V1 and V2 side-by-side | P1 | Non-breaking transition |

---

## 4. Migration Order (Dependency-Topological)

```
Phase 1: Foundation
  └── models_v2.py  (already complete — 0 changes needed)

Phase 2: Data Layer (lowest consumers)
  ├── structure_parser.py  (ExplosivePoint→ViralHighlight, add ViralReport wrapper)
  ├── prompt_builder.py    (ExplosivePoint→ViralHighlight)
  └── templates.py         (0 changes — independent)

Phase 3: Core Engine
  ├── text_rewrite.py      (RewriteSegment→ScriptSegment, StoryboardScene→ShotSpec, +RewriteOutput)
  └── storyboard.py        (RewriteSegment→ScriptSegment, StoryboardScene→ShotSpec, +Storyboard container, +StoryboardRenderer)

Phase 4: Pipeline
  └── asset_query.py       (import path fix only — 1 line change)

Phase 5: Integration
  ├── script_gen.py        (fix imports, verified after Phase 2-4 renames)
  └── __init__.py          (update public exports)

Phase 6: Verification
  └── All __main__ self-test blocks updated to V2 types
```

---

## 5. Risk Assessment

| Risk | Files Affected | Lines Affected | Mitigation |
|---|---|---|---|
| `camera_movement` → `camera_motion` typo | `storyboard.py`, `text_rewrite.py` | ~12 | Silent bug: old field name will match new default value |
| `emotion` → `emotion_target` rename | `storyboard.py`, `text_rewrite.py`, `asset_query.py` | ~15 | Same silent bug risk |
| `asset_query: str` → `keywords_for_asset_search: list[str]` | `storyboard.py`, `text_rewrite.py` | ~6 | Type error if not converted |
| `seg.rewritten_text` → `seg.text` | `storyboard.py`, `text_rewrite.py` | ~20 | AttributeError at runtime |
| `seg.purpose` → `seg.segment_type` | `storyboard.py`, `text_rewrite.py` | ~21 | AttributeError at runtime |
| `RewriteResult` split into `RewriteOutput` + `Storyboard` | `text_rewrite.py` | ~15 | Architecture change: callers must reconstruct |
| `build()` signature doubling params | `storyboard.py` | 1 | Must accept `ViralReport` + `RewriteOutput` |
| `StoryboardRenderer` missing | `storyboard.py` | ~80 (new) | `script_gen.py` reference will ImportError |
| `asset_query.py` import can't resolve `ShotSpec`/`Storyboard` | `asset_query.py` | 1 line | Runtime ImportError at module load |
