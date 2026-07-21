# Phase 1 + Phase 2 Migration Checklist

> Date: 2026-06-16
> Scope: Minimum viable migration — asset_query.py import fix + script_gen.py import fix + model_adapter.py bridge

---

## Completed Changes

### Step 1: Fix `asset_query.py`

| # | Change | File | Line | Status |
|---|---|---|---|---|
| 1 | `from .models import` → `from .models_v2 import` | `asset_query.py` | 27 | ✅ |

**Unified Diff:**
```diff
- from .models import AssetMatch, AssetQuery, ShotSpec, Storyboard
+ from .models_v2 import AssetMatch, AssetQuery, ShotSpec, Storyboard
```

---

### Step 2: Fix `script_gen.py`

| # | Change | File | Line | Status |
|---|---|---|---|---|
| 2 | Expand `from .models import (4 names)` → `from .models_v2 import (12 names)` | `script_gen.py` | 42-47 | ✅ |
| 3 | `from .structure_parser import extract_viral_highlights` → `extract_explosive_points as extract_viral_highlights` | `script_gen.py` | 49-52 | ✅ |
| 4 | `from .text_rewrite import rewrite_viral_report` → `rewrite_report as rewrite_viral_report` | `script_gen.py` | 53 | ✅ |
| 5 | `from .storyboard import StoryboardRenderer, build_storyboard` → `build_storyboard_scenes as build_storyboard` (Renderer moved to adapter) | `script_gen.py` | 54-56 | ✅ |
| 6 | Add `from .model_adapter import StoryboardRenderer, explosive_to_viral, ...` | `script_gen.py` | 59-64 | ✅ |

**Unified Diff:**
```diff
- from .models import (
-     RewriteRequest,
-     RewriteResult,
-     Storyboard,
-     AssetQuery,
- )
+ from .models_v2 import (
+     AssetMatch,
+     AssetQuery,
+     PipelineContext,
+     RewriteConfig,
+     RewriteOutput,
+     RewriteRequest,
+     RewriteResult,
+     ScriptSegment,
+     ShotSpec,
+     Storyboard,
+     ViralHighlight,
+     ViralReport,
+ )

- from .structure_parser import (
-     StructureParser,
-     extract_viral_highlights,
- )
+ from .structure_parser import (
+     StructureParser,
+     extract_explosive_points as extract_viral_highlights,
+ )

- from .text_rewrite import TextRewriter, rewrite_viral_report
+ from .text_rewrite import TextRewriter, rewrite_report as rewrite_viral_report

- from .storyboard import StoryboardBuilder, StoryboardRenderer, build_storyboard
+ from .storyboard import StoryboardBuilder, build_storyboard_scenes as build_storyboard

+ from .model_adapter import (
+     StoryboardRenderer,
+     explosive_to_viral,
+     rewrite_segment_to_script,
+     rewrite_result_to_output,
+     storyboard_scene_to_shot,
+ )
```

---

### Step 3: Create `model_adapter.py`

| # | Component | Description | Status |
|---|---|---|---|
| 7 | `explosive_to_viral()` | ExplosivePoint → ViralHighlight (1:1) | ✅ |
| 8 | `viral_to_explosive()` | ViralHighlight → ExplosivePoint (1:1) | ✅ |
| 9 | `rewrite_segment_to_script()` | RewriteSegment → ScriptSegment (rename + drop) | ✅ |
| 10 | `script_to_rewrite_segment()` | ScriptSegment → RewriteSegment (rebuild V1 fields) | ✅ |
| 11 | `storyboard_scene_to_shot()` | StoryboardScene → ShotSpec (rename + split str→list) | ✅ |
| 12 | `shot_to_storyboard_scene()` | ShotSpec → StoryboardScene (join list→str) | ✅ |
| 13 | `rewrite_result_to_output()` | V1 RewriteResult → V2 RewriteOutput (structural) | ✅ |
| 14 | `output_to_rewrite_result()` | V2 RewriteOutput → V1 RewriteResult (rebuild) | ✅ |
| 15 | `explosive_list_to_viral_report()` | list[ExplosivePoint] → ViralReport (batch) | ✅ |
| 16 | `rewrite_result_extract_storyboard()` | V1 RewriteResult → V2 Storyboard (extract) | ✅ |
| 17 | `StoryboardRenderer` class | Minimal V2-compatible renderer | ✅ |

---

### Step 4: Tests

| # | Test | Count | Status |
|---|---|---|---|
| 18 | `TestExplosiveToViral` | 6 tests | ✅ 27/27 pass |
| 19 | `TestSegmentToScript` | 5 tests | ✅ |
| 20 | `TestSceneToShot` | 5 tests | ✅ |
| 21 | `TestResultToOutput` | 5 tests | ✅ |
| 22 | `TestStoryboardRenderer` | 1 test | ✅ |
| 23 | `TestEdgeCases` | 5 tests | ✅ |

Run:
```bash
python -m pytest tests/test_model_adapter.py -v
```

---

## Files Modified

| File | Lines Changed | Type |
|---|---|---|
| `src/rewriter/asset_query.py` | 1 line | Import fix |
| `src/rewriter/script_gen.py` | ~20 lines | Import expansion + adapter imports |
| `src/rewriter/model_adapter.py` | 637 lines | **New file** — adapter functions + StoryboardRenderer |
| `tests/test_model_adapter.py` | 372 lines | **New file** — pytest 27 tests |

## Files NOT Modified (as required)

| File | Reason |
|---|---|
| `models.py` | V1 definitions — preserved as-is |
| `models_v2.py` | V2 definitions — no changes needed |
| `structure_parser.py` | V1 interface — preserved, adapted via `explosive_list_to_viral_report()` |
| `prompt_builder.py` | V1 interface — preserved, adapted via `explosive_to_viral()` |
| `text_rewrite.py` | V1 interface — preserved, adapted via `rewrite_result_to_output()` |
| `storyboard.py` | V1 interface — preserved, adapted via `storyboard_scene_to_shot()` |
| `templates.py` | Independent — no V1/V2 coupling |
| `llm_client.py` | Independent — no V1/V2 coupling |
| `__init__.py` | Independent — V1 exports preserved |

---

## Verification Commands

```bash
# 1. Syntax check all changed files
python -c "import py_compile; py_compile.compile('src/rewriter/asset_query.py', doraise=True); py_compile.compile('src/rewriter/script_gen.py', doraise=True); py_compile.compile('src/rewriter/model_adapter.py', doraise=True); print('All OK')"

# 2. Round-trip self-test (model_adapter.py)
python -m src.rewriter.model_adapter

# 3. Full pytest suite
python -m pytest tests/test_model_adapter.py -v

# 4. Verify imports resolve correctly
python -c "
from src.rewriter.asset_query import AssetQueryGenerator
from src.rewriter.script_gen import ScriptGenerationPipeline
from src.rewriter.model_adapter import explosive_to_viral, rewrite_result_to_output, StoryboardRenderer
print('All imports resolved')
"

# 5. Type annotation check (requires mypy)
# pip install mypy
# mypy src/rewriter/model_adapter.py --ignore-missing-imports
```
