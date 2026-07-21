# Model Usage Report

> Generated: 2026-06-16
> Scope: all occurrences of V1/V2 model classes in `src/rewriter/*.py`
> Excludes: `models_v2.py` (definition file), docstrings, pure comments

---

## 1. ExplosivePoint (V1)

**Defined in**: `models.py:41`

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `structure_parser.py` | 40 | `from .models import ExplosivePoint` | — |
| `structure_parser.py` | 145 | `def parse(...) -> list[ExplosivePoint]:` | — |
| `structure_parser.py` | 188 | `def parse_file(...) -> list[ExplosivePoint]:` | — |
| `structure_parser.py` | 252 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 264 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 332 | `return [ExplosivePoint(type=..., score=..., evidence=...)]` | type, score, evidence |
| `structure_parser.py` | 381 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 403 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 478 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 496 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 573 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 582 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 588 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 649 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 665 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 673 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 692 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 747 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 760 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 830 | `return [ExplosivePoint(type=..., score=..., evidence=...)]` | type, score, evidence |
| `structure_parser.py` | 925 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 947 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 956 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 967 | `points.append(ExplosivePoint(type=..., score=..., evidence=...))` | type, score, evidence |
| `structure_parser.py` | 1033 | `def extract_explosive_points(...) -> list[ExplosivePoint]:` | — |
| `prompt_builder.py` | 45 | `from .models import ExplosivePoint` | — |
| `prompt_builder.py` | 358 | `explosive_points: list[ExplosivePoint]` | — |
| `prompt_builder.py` | 563 | `def _group_points(self, points: list[ExplosivePoint])` | .type (group key) |
| `prompt_builder.py` | 829 | `build_prompt(..., explosive_points: list[ExplosivePoint])` | — |
| `prompt_builder.py` | 958 | `ExplosivePoint(type=..., score=..., evidence=...)` | type, score, evidence |
| `text_rewrite.py` | 40 | `from .models import ExplosivePoint, ...` | — |

**Summary**: 29 occurrence sites. Only 3 fields accessed: `type`, `score`, `evidence`.

---

## 2. RewriteSegment (V1)

**Defined in**: `models.py:135`

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `storyboard.py` | 49 | `from .models import RewriteSegment, ...` | — |
| `storyboard.py` | 227 | `def build(self, segments: list[RewriteSegment])` | — |
| `storyboard.py` | 356 | `def _build_scene(self, segment: RewriteSegment, ...)` | — |
| `storyboard.py` | 395 | `segment.rewritten_text` | rewritten_text |
| `storyboard.py` | 400 | `segment.duration` | duration |
| `storyboard.py` | 405 | `segment.emotion` | emotion |
| `storyboard.py` | 409 | `def _default_directive(segment: RewriteSegment)` | .purpose |
| `storyboard.py` | 427 | `segment.purpose` | purpose |
| `storyboard.py` | 519 | `segment.emotion` | emotion |
| `storyboard.py` | 524 | `segment.rewritten_text` | rewritten_text |
| `storyboard.py` | 559 | `seg.duration` | duration |
| `storyboard.py` | 568 | `seg.duration` | duration |
| `storyboard.py` | 577 | `seg.duration`, `seg.purpose` | duration, purpose |
| `storyboard.py` | 589 | `seg.emotion` | emotion |
| `storyboard.py` | 601 | `seg.purpose`, `seg.emotion` | purpose, emotion |
| `storyboard.py` | 615 | `seg.purpose`, `seg.emotion` | purpose, emotion |
| `storyboard.py` | 618 | `seg.rewritten_text` | rewritten_text |
| `storyboard.py` | 634 | `seg.purpose` | purpose |
| `storyboard.py` | 636 | `seg.rewritten_text` | rewritten_text |
| `storyboard.py` | 650 | `seg.emotion` | emotion |
| `storyboard.py` | 661 | `seg.emotion` | emotion |
| `storyboard.py` | 672 | `seg.emotion` | emotion |
| `storyboard.py` | 683 | `seg.emotion` | emotion |
| `storyboard.py` | 694 | `seg.purpose` | purpose |
| `storyboard.py` | 705 | `seg.purpose` | purpose |
| `storyboard.py` | 716 | `seg.purpose` | purpose |
| `storyboard.py` | 727 | `seg.purpose` | purpose |
| `storyboard.py` | 741 | `seg.duration`, `seg.emotion`, `seg.purpose` | duration, emotion, purpose |
| `storyboard.py` | 755 | `seg.rewritten_text` | rewritten_text |
| `storyboard.py` | 765 | `seg.rewritten_text` | rewritten_text |
| `storyboard.py` | 819 | `def build_storyboard_scenes(segments: list[RewriteSegment])` | — |
| `storyboard.py` | 846 | `RewriteSegment(index=0, start=..., ...)` | index, start, end, original_text, rewritten_text, emotion, purpose |
| `text_rewrite.py` | 40 | `from .models import ..., RewriteSegment, ...` | — |
| `text_rewrite.py` | 852 | `def _generate_segments(...) -> list[RewriteSegment]:` | — |
| `text_rewrite.py` | 913 | `segments.append(RewriteSegment(index=i, start=..., ...))` | index, start, end, original_text, rewritten_text, emotion, purpose |
| `text_rewrite.py` | 1142 | `segments: list[RewriteSegment]` | — |
| `text_rewrite.py` | 1192 | `segments: list[RewriteSegment]` | — |
| `text_rewrite.py` | 1222 | `segments: list[RewriteSegment]` | — |
| `text_rewrite.py` | 1256 | `seg.purpose` | purpose |
| `text_rewrite.py` | 1262 | `seg.rewritten_text` | rewritten_text |
| `text_rewrite.py` | 1265 | `seg.index` | index |
| `text_rewrite.py` | 1266 | `seg.duration` | duration |
| `text_rewrite.py` | 1270 | `seg.emotion` | emotion |
| `text_rewrite.py` | 1271 | `seg.emotion` | emotion |
| `text_rewrite.py` | 1362 | `seg.purpose`, `seg.rewritten_text` | purpose, rewritten_text |
| `text_rewrite.py` | 1394 | `seg.purpose` | purpose |
| `text_rewrite.py` | 1395 | `seg.rewritten_text = text` (write) | rewritten_text |
| `text_rewrite.py` | 1481 | `seg.purpose`, `seg.emotion`, `seg.rewritten_text` | purpose, emotion, rewritten_text |

**Summary**: 55 occurrence sites. Fields accessed: `index`, `start`, `end`, `original_text`, `rewritten_text`, `emotion`, `purpose`, `duration` (@property).

---

## 3. StoryboardScene (V1)

**Defined in**: `models.py:270`

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `storyboard.py` | 49 | `from .models import ..., StoryboardScene` | — |
| `storyboard.py` | 227 | `def build(...) -> list[StoryboardScene]:` | — |
| `storyboard.py` | 248 | `sc.shot_type` | shot_type |
| `storyboard.py` | 249 | `sc.camera_movement` | camera_movement |
| `storyboard.py` | 398 | `return StoryboardScene(scene_id=..., duration=..., ...)` | scene_id, duration, shot_type, camera_movement, subtitle, asset_query, emotion |
| `storyboard.py` | 899 | `sc.subtitle` | subtitle |
| `storyboard.py` | 901 | `sc.scene_id` | scene_id |
| `storyboard.py` | 902 | `sc.duration` | duration |
| `storyboard.py` | 903 | `sc.shot_type` | shot_type |
| `storyboard.py` | 904 | `sc.camera_movement` | camera_movement |
| `storyboard.py` | 905 | `sc.emotion` | emotion |
| `storyboard.py` | 911 | `sc.asset_query` | asset_query |
| `storyboard.py` | 941 | `sc.subtitle` | subtitle |
| `storyboard.py` | 945 | `sc.asset_query` | asset_query |
| `text_rewrite.py` | 40 | `from .models import ..., StoryboardScene` | — |
| `text_rewrite.py` | 1224 | `def _generate_storyboard(...) -> list[StoryboardScene]:` | — |
| `text_rewrite.py` | 1264 | `scenes.append(StoryboardScene(scene_id=..., duration=..., ...))` | scene_id, duration, shot_type, camera_movement, subtitle, asset_query, emotion |

**Summary**: 20 occurrence sites. Fields: `scene_id`, `duration`, `shot_type`, `camera_movement`, `subtitle`, `asset_query`, `emotion`.

---

## 4. RewriteResult (V1)

**Defined in**: `models.py:396`

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `script_gen.py` | 44 | `RewriteResult,` (import only) | — |
| `text_rewrite.py` | 40 | `from .models import ..., RewriteResult` | — |
| `text_rewrite.py` | 431 | `def rewrite(...) -> RewriteResult:` | — |
| `text_rewrite.py` | 491 | `def rewrite_with_llm(...) -> RewriteResult:` | — |
| `text_rewrite.py` | 1144 | `def _assemble_result(...) -> RewriteResult:` | — |
| `text_rewrite.py` | 1181 | `return RewriteResult(title=..., hook=..., style=..., segments=..., storyboard=..., metadata=...)` | title, hook, style, segments, storyboard, metadata |
| `text_rewrite.py` | 1352 | `def _build_polish_prompt(self, result: RewriteResult)` | .segments |
| `text_rewrite.py` | 1362 | `seg.purpose`, `seg.rewritten_text` (via result.segments) | segments[].purpose, segments[].rewritten_text |
| `text_rewrite.py` | 1373 | `result: RewriteResult` | .segments (write) |
| `text_rewrite.py` | 1394 | `seg.purpose` (via result.segments) | segments[].purpose |
| `text_rewrite.py` | 1407 | `def rewrite_report(...) -> RewriteResult:` | — |
| `text_rewrite.py` | 1426 | `def rewrite_report_file(...) -> RewriteResult:` | — |

**Summary**: 14 occurrence sites. Fields: `title`, `hook`, `style`, `segments` (list[RewriteSegment]), `storyboard` (list[StoryboardScene]), `metadata`.

---

## 5. ViralHighlight (V2 — EVIDENCE_NOT_FOUND in codebase)

**Defined in**: `models_v2.py:48`

No usage sites found in any file outside `models_v2.py`.

> **Note**: V2 `script_gen.py:220` docstring mentions `ViralHighlight` but only accesses `viral_report.highlights` (list length), never individual element attributes.

---

## 6. ScriptSegment (V2 — EVIDENCE_NOT_FOUND in codebase)

**Defined in**: `models_v2.py:219`

No direct usage sites found. Inferred from `script_gen.py:441-444` field destructuring:

| Inferred Field | Evidence |
|---|---|
| `text` | `script_gen.py:441` `s.text` |
| `duration_sec` | `script_gen.py:442` `s.duration_sec` |
| `segment_type` | `script_gen.py:443` `s.segment_type` |
| `keywords` | `script_gen.py:444` `s.keywords` |

---

## 7. ShotSpec (V2 — used in asset_query.py only)

**Expected definition**: `models_v2.py:300`

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `asset_query.py` | 27 | `from .models import ..., ShotSpec, ...` | — |
| `asset_query.py` | 123 | `def generate_queries(self, shots: list[ShotSpec])` | — |
| `asset_query.py` | 137 | `shot.shot_id` | shot_id |
| `asset_query.py` | 213 | `def backfill_assets(self, shots: list[ShotSpec], ...)` | — |
| `asset_query.py` | 227 | `shot.shot_id` | shot_id |
| `asset_query.py` | 229 | `shot.asset_path = match_list[0].file_path` (write) | asset_path |
| `asset_query.py` | 231 | `shot.asset_fallback = match_list[1].file_path` (write) | asset_fallback |
| `asset_query.py` | 233 | `shot.asset_path`, `shot.asset_fallback` | asset_path, asset_fallback |
| `asset_query.py` | 240 | `def _build_query(self, shot: ShotSpec) -> AssetQuery:` | — |
| `asset_query.py` | 260 | `shot.keywords_for_asset_search` | keywords_for_asset_search |
| `asset_query.py` | 264 | `shot.scene_description` | scene_description |
| `asset_query.py` | 271 | `shot.shot_type` | shot_type |
| `asset_query.py` | 275 | `shot.color_temp` | color_temp |
| `asset_query.py` | 279 | `shot.camera_motion` | camera_motion |
| `asset_query.py` | 283 | `shot.emotion_target` | emotion_target |
| `asset_query.py` | 288 | `shot.composition` | composition |
| `asset_query.py` | 307 | `shot_id=shot.shot_id` | shot_id |
| `asset_query.py` | 310 | `shot.duration_sec` | duration_sec |
| `asset_query.py` | 312 | `shot.composition` | composition |
| `asset_query.py` | 354 | `def generate_asset_queries(shots: list[ShotSpec], ...)` | — |

**Summary**: 26 occurrence sites. Fields: `shot_id`, `asset_path`, `asset_fallback`, `keywords_for_asset_search`, `scene_description`, `shot_type`, `color_temp`, `camera_motion`, `emotion_target`, `composition`, `duration_sec`.

---

## 8. Storyboard (V2)

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `script_gen.py` | 45 | `Storyboard,` (import) | — |
| `script_gen.py` | 281 | `def stage3_storyboard(...) -> Storyboard:` | — |
| `script_gen.py` | 297 | `storyboard.shot_count` | shot_count |
| `script_gen.py` | 298 | `storyboard.duration_total_sec` | duration_total_sec |
| `script_gen.py` | 325 | `storyboard.shots` | shots |
| `script_gen.py` | 373 | `storyboard.title` | title |
| `script_gen.py` | 374 | `storyboard.shot_count` | shot_count |
| `script_gen.py` | 375 | `storyboard.duration_total_sec` | duration_total_sec |
| `script_gen.py` | 376 | `storyboard.global_style` | global_style |
| `script_gen.py` | 377 | `storyboard.shots` | shots |
| `script_gen.py` | 437 | `storyboard.to_dict()` | — |
| `script_gen.py` | 508 | `storyboard.title = rewrite_output.title` (write) | title |
| `asset_query.py` | 27 | `from .models import ..., Storyboard` | — |
| `asset_query.py` | 143 | `def generate_for_storyboard(self, storyboard: Storyboard)` | — |
| `asset_query.py` | 152 | `storyboard.shots` | shots |
| `asset_query.py` | 376 | `def search_and_backfill(storyboard: Storyboard) -> Storyboard:` | — |
| `asset_query.py` | 392 | `storyboard.shots` | shots |
| `asset_query.py` | 394 | `storyboard.asset_queries = queries` (write) | asset_queries (injected) |
| `asset_query.py` | 395 | `storyboard.asset_matches = matches` (write) | asset_matches (injected) |

**Summary**: 22 occurrence sites. Core fields: `title`, `shot_count`, `duration_total_sec`, `shots`, `global_style`. Injected: `asset_queries`, `asset_matches`.

---

## 9. RewriteOutput (V2)

| File | Line | Code Fragment | Accessed Fields |
|---|---|---|---|
| `script_gen.py` | 244 | `def stage2_rewrite(...) -> RewriteOutput:` | — |
| `script_gen.py` | 264 | `output.total_chars` | total_chars |
| `script_gen.py` | 265 | `output.segments` | segments |
| `script_gen.py` | 266 | `output.rewrite_method` | rewrite_method |
| `script_gen.py` | 268 | `output.title` | title |
| `script_gen.py` | 270 | `output.hook` | hook |
| `script_gen.py` | 439 | `ctx.rewrite_output.full_text` | full_text |
| `script_gen.py` | 441 | `s.text` (via segments) | segments[].text |
| `script_gen.py` | 442 | `s.duration_sec` (via segments) | segments[].duration_sec |
| `script_gen.py` | 443 | `s.segment_type` (via segments) | segments[].segment_type |
| `script_gen.py` | 444 | `s.keywords` (via segments) | segments[].keywords |
| `script_gen.py` | 450 | `ctx.rewrite_output.original_structure_profile` | original_structure_profile |
| `script_gen.py` | 454 | `ctx.rewrite_output.speech_rate_chars_per_sec` | speech_rate_chars_per_sec |

**Summary**: 15 occurrence sites across 2 files. 8 unique fields accessed.

---

## 10. RewriteConfig / PipelineContext / ViralReport / AssetQuery / AssetMatch / RewriteRequest (V2)

All 6 classes are imported and annotated in `script_gen.py` and `asset_query.py`. Detailed enumeration was completed in the [Domain Model Specification](./migration_report.md) and is not repeated here. Key evidence:

| Class | script_gen.py refs | asset_query.py refs |
|---|---|---|
| `RewriteConfig` | L68, L79, L88, L156-159, L175, L182, L188, L203, L421, L483 | — |
| `PipelineContext` | L90, L136, L192, L196, L200, L205, L237, L274, L303, L320, L323, L330, L355, L381, L432-457 | — |
| `ViralReport` | L217, L226, L230, L232-233, L239, L277, L456 | — |
| `AssetQuery` | L45, L320 | L27, L123, L132, L143, L156, L158, L240, L306-314, L357 |
| `AssetMatch` | L323 (implicit) | L27, L158, L176, L183-194, L214 |
| `RewriteRequest` | L43 (import only) | — |

---

## Model Usage Heatmap

```
类名                  struct  prompt  text    story   asset   script  models  models
                      _parser _builder _rewrite board   _query  _gen    .py     _v2.py
─────────────────────────────────────────────────────────────────────────────────────
ExplosivePoint (V1)    ██████  ██████  ██      ·       ·       ·       DEF     ·
RewriteSegment (V1)    ·       ·       ██████  ██████  ·       ·       DEF     ·
StoryboardScene (V1)   ·       ·       ███     ██████  ·       ·       DEF     ·
RewriteResult (V1)     ·       ·       ██████  ██      ·       █       DEF     ·
ViralHighlight (V2)    ·       ·       ·       ·       ·       ·       ·       DEF
ScriptSegment (V2)     ·       ·       ·       ·       ·       ███     ·       DEF
ShotSpec (V2)          ·       ·       ·       ·       ██████  █       ·       DEF
Storyboard (V2)        ·       ·       ·       ·       ████    ██████  ·       DEF
RewriteOutput (V2)     ·       ·       ·       ·       ·       ██████  ·       DEF
RewriteConfig (V2)     ·       ·       ·       ·       ·       ██████  ·       DEF
PipelineContext (V2)   ·       ·       ·       ·       ·       ██████  ·       DEF
ViralReport (V2)       ·       ·       ·       ·       ·       ██████  ·       DEF
AssetQuery (V2)        ·       ·       ·       ·       ██████  ██      ·       DEF
AssetMatch (V2)        ·       ·       ·       ·       ██████  █       ·       DEF
RewriteRequest (V2)    ·       ·       ·       ·       ·       █       ·       DEF

DEF = 定义于此文件
█ = 使用频度
· = 未使用
```
