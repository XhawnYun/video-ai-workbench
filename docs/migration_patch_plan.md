# Phase 3: Migration Patch Plan

> Generated: 2026-06-16
> Scope: `text_rewrite.py` + `storyboard.py` + `structure_parser.py`
> Principle: **Read-only scan — no files modified.**

---

## 0. Structure Parser — Special Case

**ExplosivePoint fields are IDENTICAL to ViralHighlight:**

| V1 | V2 | Change? |
|---|---|---|
| `.type` | `.type` | None |
| `.score` | `.score` | None |
| `.evidence` | `.evidence` | None |

`structure_parser.py` has **0 field-name changes**. The only change is class name `ExplosivePoint(...)` → `ViralHighlight(...)` in 30 constructor calls. This is handled by `model_adapter.explosive_to_viral()` in Phase 2 — **no edits to structure_parser.py required**.

**Status: PRESERVED via adapter. Skip all 30 lines below.**

---

## 1. `text_rewrite.py` — 24 Change Sites

### 1.1 Constructor: RewriteSegment → ScriptSegment

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| T1 | 913 | `RewriteSegment(index=i, start=round(current_time,1), end=round(current_time+dur,1), original_text=original_text, rewritten_text=text, emotion=emotion_map.get(purpose,"neutral"), purpose=purpose)` | `ScriptSegment(text=text, duration_sec=dur, segment_type=purpose, keywords=[])` | **HIGH** — 7 args→4 args |

**Notes**: `index`, `start`, `end`, `original_text`, `emotion` are deleted. `rewritten_text`→`text`. `purpose`→`segment_type`. `keywords` is new with default `[]`. The `emotion_map` lookup must move to ShotSpec construction instead.

---

### 1.2 Field Access: seg.* (RewriteSegment → ScriptSegment)

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| T2 | 1158 | `segments[0].rewritten_text` | `segments[0].text` | **HIGH** |
| T3 | 1209 | `segments[0].rewritten_text` | `segments[0].text` | **HIGH** |
| T4 | 1259 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| T5 | 1262 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| T6 | 1265 | `seg.index` | *(delete — use loop counter `i`)* | **LOW** — caller has `i` from enumerate |
| T7 | 1266 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| T8 | 1270 | `seg.emotion` (in f-string) | *(delete — V2 ScriptSegment has no `emotion`; get from emotion_map context)* | **MEDIUM** |
| T9 | 1271 | `emotion=seg.emotion` | *(delete — emotion now on ShotSpec via mapping, not ScriptSegment)* | **MEDIUM** |
| T10 | 1362 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| T11 | 1362 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| T12 | 1394 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| T13 | 1395 | `seg.rewritten_text = text` | `seg.text = text` | **HIGH** |
| T14 | 1481 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| T15 | 1481 | `seg.emotion` | *(delete — ScriptSegment has no emotion)* | **LOW** |
| T16 | 1481 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| T17 | 1485 | `result1.segments[0].purpose` | `result1.segments[0].segment_type` | **HIGH** |
| T18 | 1486 | `result1.segments[0].emotion` | *(delete — ScriptSegment has no emotion)* | **LOW** |
| T19 | 1521 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| T20 | 1521 | `seg.emotion` | *(delete)* | **LOW** |
| T21 | 1521 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| T22 | 1521 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| T23 | 1528 | `result2.segments[0].duration` | `result2.segments[0].duration_sec` | **HIGH** |

---

### 1.3 Constructor: StoryboardScene → ShotSpec

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| T24 | 1264-1271 | `StoryboardScene(scene_id=seg.index+1, duration=seg.duration, shot_type=shot_type, camera_movement=cam, subtitle=subtitle, asset_query=f"{query} {seg.emotion}", emotion=seg.emotion)` | `ShotSpec(shot_id=i+1, duration_sec=seg.duration_sec, shot_type=shot_type, camera_motion=cam, scene_description=seg.text[:35], keywords_for_asset_search=[query], emotion_target=emotion_map.get(purpose,"neutral"), asset_path="", asset_fallback="", color_temp="neutral", composition="center")` | **HIGH** — 7 args → 11 args |

**Mapping details**:
- `scene_id=seg.index+1` → `shot_id=i+1` (use loop counter)
- `duration=seg.duration` → `duration_sec=seg.duration_sec`
- `camera_movement=cam` → `camera_motion=cam`
- `subtitle=subtitle` → `scene_description=seg.text[:35]`
- `asset_query=f"{query} {seg.emotion}"` → `keywords_for_asset_search=[query]` (type changes str→list[str])
- `emotion=seg.emotion` → `emotion_target=emotion_map.get(purpose,"neutral")`
- New required fields: `asset_path=""`, `asset_fallback=""`, `color_temp="neutral"`, `composition="center"`

---

## 2. `storyboard.py` — 47 Change Sites

### 2.1 Constructor: StoryboardScene → ShotSpec

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| S1 | 398-406 | `StoryboardScene(scene_id=scene_id, duration=round(segment.duration,1), shot_type=directive.shot_type, camera_movement=directive.camera_movement, subtitle=subtitle, asset_query=asset_query, emotion=segment.emotion)` | `ShotSpec(shot_id=scene_id, duration_sec=round(segment.duration_sec,1), shot_type=directive.shot_type, camera_motion=directive.camera_motion, scene_description=subtitle, keywords_for_asset_search=asset_query.split() if asset_query else [], emotion_target=segment.emotion, asset_path="", asset_fallback="", color_temp="neutral", composition="center")` | **HIGH** |

---

### 2.2 Field Access: seg.* (RewriteSegment → ScriptSegment)

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| S2 | 313 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| S3 | 314 | `seg.emotion` | *(delete — ScriptSegment has no emotion)* | **MEDIUM** |
| S4 | 315 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S5 | 316 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| S6 | 395 | `segment.rewritten_text` | `segment.text` | **HIGH** |
| S7 | 400 | `segment.duration` | `segment.duration_sec` | **HIGH** |
| S8 | 405 | `segment.emotion` | *(delete — ScriptSegment has no emotion; use emotion_target on ShotSpec)* | **MEDIUM** |
| S9 | 427 | `segment.purpose` | `segment.segment_type` | **HIGH** |
| S10 | 519 | `segment.emotion` | *(delete — get from emotion mapping context)* | **MEDIUM** |
| S11 | 524 | `segment.rewritten_text` | `segment.text` | **HIGH** |

---

### 2.3 Rule Lambda Conditions (seg.* → seg.*)

These are **25 lambda expressions** inside `_build_default_rules()`. All access `seg` as `RewriteSegment` → need `ScriptSegment` field names.

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| S12 | 559 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| S13 | 568 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| S14 | 577 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| S15 | 577 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S16 | 589 | `seg.emotion` | *(delete — needs alternative emotion source)* | **HIGH** — **DEPENDENCY BREAK** |
| S17 | 601 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S18 | 602 | `seg.emotion` | *(delete)* | **HIGH** |
| S19 | 615 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S20 | 616 | `seg.emotion` | *(delete)* | **HIGH** |
| S21 | 618 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| S22 | 634 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S23 | 636 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| S24 | 650 | `seg.emotion` | *(delete)* | **HIGH** |
| S25 | 661 | `seg.emotion` | *(delete)* | **HIGH** |
| S26 | 672 | `seg.emotion` | *(delete)* | **HIGH** |
| S27 | 683 | `seg.emotion` | *(delete)* | **HIGH** |
| S28 | 694 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S29 | 705 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S30 | 716 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S31 | 727 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S32 | 741 | `seg.duration` | `seg.duration_sec` | **HIGH** |
| S33 | 742 | `seg.emotion` | *(delete)* | **HIGH** |
| S34 | 743 | `seg.purpose` | `seg.segment_type` | **HIGH** |
| S35 | 755 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| S36 | 765 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| S37 | 766 | `seg.rewritten_text` | `seg.text` | **HIGH** |
| S38 | 767 | `seg.rewritten_text` | `seg.text` | **HIGH** |

> **CRITICAL DEPENDENCY**: Lines S16-S34 use `seg.emotion` in rule conditions. V2 `ScriptSegment` has **no `emotion` field**. These rules must be refactored to use an alternative emotion source (e.g., `ShotDirective.emotion_target`, a lookup table keyed by `segment_type`, or a parallel `emotion_map`).

---

### 2.4 Field Access: sc.* / scene.* (StoryboardScene → ShotSpec)

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| S39 | 38 (docstring) | `sc.camera_movement` | `sc.camera_motion` | **LOW** |
| S40 | 248 | `sc.shot_type` | `sc.shot_type` *(unchanged)* | None |
| S41 | 249 | `sc.camera_movement` | `sc.camera_motion` | **HIGH** |
| S42 | 307 | `scene.scene_id` | `scene.shot_id` | **HIGH** |
| S43 | 319 | `scene.shot_type` | `scene.shot_type` *(unchanged)* | None |
| S44 | 320 | `scene.shot_type` | `scene.shot_type` *(unchanged)* | None |
| S45 | 322 | `scene.scene_id` | `scene.shot_id` | **HIGH** |
| S46 | 323 | `scene.shot_type` | `scene.shot_type` *(unchanged)* | None |
| S47 | 326 | `scene.camera_movement` | `scene.camera_motion` | **HIGH** |
| S48 | 327 | `scene.camera_movement` | `scene.camera_motion` | **HIGH** |
| S49 | 329 | `scene.scene_id` | `scene.shot_id` | **HIGH** |
| S50 | 330 | `scene.camera_movement` | `scene.camera_motion` | **HIGH** |
| S51 | 333 | `scene.scene_id` | `scene.shot_id` | **HIGH** |

---

### 2.5 Self-test Block: sc.* assertions

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| S52 | 899 | `sc.subtitle` | `sc.scene_description` | **HIGH** |
| S53 | 901 | `sc.scene_id` | `sc.shot_id` | **HIGH** |
| S54 | 902 | `sc.duration` | `sc.duration_sec` | **HIGH** |
| S55 | 904 | `sc.camera_movement` | `sc.camera_motion` | **HIGH** |
| S56 | 905 | `sc.emotion` | `sc.emotion_target` | **HIGH** |
| S57 | 911 | `sc.asset_query` | `" ".join(sc.keywords_for_asset_search)` | **HIGH** |
| S58 | 918 | `scenes[0].camera_movement` | `scenes[0].camera_motion` | **HIGH** |
| S59 | 922 | `scenes[1].camera_movement` | `scenes[1].camera_motion` | **HIGH** |
| S60 | 926 | `scenes[2].camera_movement` | `scenes[2].camera_motion` | **HIGH** |
| S61 | 929 | `scenes[3].camera_movement` | `scenes[3].camera_motion` | **HIGH** |
| S62 | 933 | `scenes[4].camera_movement` | `scenes[4].camera_motion` | **HIGH** |
| S63 | 937 | `scenes[5].duration` | `scenes[5].duration_sec` | **HIGH** |
| S64 | 941 | `sc.subtitle` | `sc.scene_description` | **HIGH** |
| S65 | 945 | `sc.asset_query` | `sc.keywords_for_asset_search` (list — truthiness check changes) | **HIGH** |
| S66 | 973 | `restored.scene_id` | `restored.shot_id` | **HIGH** |
| S67 | 975 | `restored.camera_movement` | `restored.camera_motion` | **HIGH** |

---

### 2.6 Constructor: RewriteSegment → ScriptSegment (test block)

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| S68 | 846-852 | `RewriteSegment(index=0, start=0.0, end=2.0, original_text="", rewritten_text="震惊！...", emotion="surprise", purpose="hook")` | `ScriptSegment(text="震惊！...", duration_sec=2.0, segment_type="hook", keywords=[])` | **LOW** — test only |
| S69 | 853-859 | `RewriteSegment(index=1, start=2.0, end=6.0, original_text="", rewritten_text="每次...", emotion="anxiety", purpose="pain_point")` | `ScriptSegment(text="每次...", duration_sec=4.0, segment_type="pain_point", keywords=[])` | **LOW** |
| S70 | 860-866 | `RewriteSegment(index=2, start=6.0, end=13.0, ...)` | `ScriptSegment(text="其实...", duration_sec=7.0, segment_type="solution", keywords=[])` | **LOW** |
| S71 | 867-873 | `RewriteSegment(index=3, ...)` | `ScriptSegment(text="我已经...", duration_sec=4.0, segment_type="social_proof", keywords=[])` | **LOW** |
| S72 | 874-880 | `RewriteSegment(index=4, ...)` | `ScriptSegment(text="赶紧...", duration_sec=3.0, segment_type="cta", keywords=[])` | **LOW** |
| S73 | 881-887 | `RewriteSegment(index=5, ...)` | `ScriptSegment(text="注意！...", duration_sec=1.5, segment_type="hook", keywords=[])` | **LOW** |

---

### 2.7 Internal: directive.camera_movement (ShotDirective — NOT A V1 CLASS)

| # | Line | Old | New | Risk |
|---|---|---|---|---|
| — | 402 | `camera_movement=directive.camera_movement` | *(unchanged — ShotDirective field, not StoryboardScene)* | None |
| — | 799 | `d.camera_movement = camera_movement` | *(unchanged — ShotDirective)* | None |

---

## 3. Risk Summary

| Risk | Count | Description |
|---|---|---|
| **HIGH** | 65 | Direct field rename — causes `AttributeError` at runtime |
| **MEDIUM** | 8 | Field deletion (`seg.emotion`) — requires logic refactor |
| **LOW** | 13 | Test-only changes or cosmetic |
| **DEPENDENCY BREAK** | 13 | `seg.emotion` in rule conditions — V2 ScriptSegment has no emotion field |

---

## 4. Dependency Graph

```
Phase 3a: Field Renames (mechanical, no logic change)
├── seg.rewritten_text → seg.text                        (16 sites)
├── seg.purpose → seg.segment_type                       (18 sites)
├── seg.duration → seg.duration_sec                      (9 sites)
├── seg.index → loop counter                             (1 site)
├── sc.camera_movement → sc.camera_motion                (12 sites)
├── sc.scene_id → sc.shot_id                             (7 sites)
├── sc.duration → sc.duration_sec                        (2 sites)
├── sc.emotion → sc.emotion_target                       (2 sites)
├── sc.subtitle → sc.scene_description                   (2 sites)
└── sc.asset_query → sc.keywords_for_asset_search        (2 sites)

Phase 3b: Constructor Changes
├── RewriteSegment(...) → ScriptSegment(...)             (2 prod + 6 test)
└── StoryboardScene(...) → ShotSpec(...)                 (2 prod)

Phase 3c: Logic Refactor (DEPENDENCY on Phase 3a)
└── seg.emotion deletion — 13 rule conditions need alternative emotion source
    Options:
    A) Pass emotion_map as closure variable to rule lambdas
    B) Add emotion field to ScriptSegment (breaks V2 purity)
    C) Move emotion-based rules to operate on ShotSpec instead of ScriptSegment
    D) Compute emotion from segment_type via lookup table

Phase 3d: Test Block Update (DEPENDENCY on Phase 3a+3b)
└── All __main__ assertions updated to V2 field names
```

---

## 5. Modification Order

**DO NOT proceed to next step until current step passes all tests.**

```
Step 1 (text_rewrite.py: T2-T23)
   → seg.* field renames only (no constructor changes yet)
   → purpose→segment_type, rewritten_text→text, duration→duration_sec
   → Run existing tests: python -m src.rewriter.text_rewrite
   → Expected: AttributeError on old field names — ALL must be fixed

Step 2 (text_rewrite.py: T1)
   → RewriteSegment(...) → ScriptSegment(...) constructor change
   → Delete index/start/end/original_text/emotion args
   → Run: python -m src.rewriter.text_rewrite
   → Expected: ScriptSegment has no emotion — test assertions fail

Step 3 (text_rewrite.py: T24)
   → StoryboardScene(...) → ShotSpec(...) constructor change
   → Add new required V2 fields (asset_path, asset_fallback, color_temp, composition)
   → Run: python -m src.rewriter.text_rewrite
   → Expected: ShotSpec constructor OK, test assertions referencing old fields fail

Step 4 (storyboard.py: S2-S11)
   → seg.* field renames in production code
   → purpose→segment_type, rewritten_text→text, duration→duration_sec

Step 5 (storyboard.py: S12-S38)
   → seg.* field renames in rule lambdas
   → seg.emotion references — TEMPORARILY replace with lookup
   → THIS IS THE HARDEST STEP

Step 6 (storyboard.py: S1)
   → StoryboardScene(...) → ShotSpec(...) constructor

Step 7 (storyboard.py: S39-S51)
   → sc.* / scene.* field renames

Step 8 (storyboard.py: S52-S73)
   → Test block updates

Step 9: Integration test
   → python -m src.rewriter.storyboard
   → python -m src.rewriter.text_rewrite
```

---

## 6. structure_parser.py — No Changes Required

All 30 `ExplosivePoint(...)` constructor calls at lines 252-967 use fields `type`, `score`, `evidence` — which are **identical** to `ViralHighlight` fields. The adapter `explosive_to_viral()` handles the class-name conversion. No edits needed.

| Reason | Detail |
|---|---|
| Field names | `type`, `score`, `evidence` — identical in both V1 and V2 |
| Constructor | `ExplosivePoint(...)` → `ViralHighlight(...)` handled by adapter |
| Interface | `parse() → list[ExplosivePoint]` preserved; adapter wraps to `ViralReport` |
