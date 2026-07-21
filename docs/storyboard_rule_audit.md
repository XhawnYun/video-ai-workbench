# Storyboard Rule Audit — 13 DEPENDENCY BREAK Sites

> Generated: 2026-06-16
> Source: `src/rewriter/storyboard.py` lines 546-769
> Root cause: V2 `ScriptSegment` has no `emotion` field; V2 `ScriptSegment` renames `rewritten_text`→`text`, `purpose`→`segment_type`, `duration`→`duration_sec`

---

## Rule Invocation Context

```python
# storyboard.py:383 — how rules are called today
if rule.condition(segment):             # segment is RewriteSegment
    rule.apply(directive, segment)      # directive is ShotDirective
```

After migration, `segment` becomes `ScriptSegment`. The `lambda seg:` in each rule closes over `seg` which will be a `ScriptSegment` instance.

**Available sources of emotion post-migration:**

| Source | Access Pattern | Availability |
|---|---|---|
| `ScriptSegment.segment_type` | `seg.segment_type` | Always available |
| `ShotDirective` (default from purpose) | `directive` (in apply only) | Not available in condition |
| External `emotion_map: dict[str,str]` | `emotion_map[seg.segment_type]` | Must be injected |
| `RuleContext` dataclass | `ctx.emotion_for(seg)` | Must be created |
| `ShotSpec.emotion_target` | Not available — ShotSpec not yet built | N/A |

**Bottom line**: `condition` lambdas only receive `seg`. Any emotion information must either be on `seg` itself or captured in a closure.

---

## Rule-by-Rule Audit

### R1: `emotion_shake` (L585-593)

**Priority**: 170 | **Category**: emotion

```python
# CURRENT (V1)
ShotRule(
    name="emotion_shake",
    priority=170,
    category="emotion",
    condition=lambda seg: seg.emotion == "excitement",     # ← BREAK
    apply=lambda d, seg: self._set_cam(
        d, "shake", "excitement→镜头抖动"
    ),
)
```

| Field | V1 | V2 | Status |
|---|---|---|---|
| `seg.emotion` | `str` | **DELETED** | BREAK |

**3 Migration Options:**

```python
# Option A: emotion_map closure (recommended)
# In _build_default_rules, capture emotion_map in lambda closure:
emotion_map = {"hook":"curiosity","pain_point":"anxiety","solution":"confidence",
               "social_proof":"trust","cta":"enthusiasm"}
# ...
condition=lambda seg: emotion_map.get(seg.segment_type) == "excitement",

# Option B: segment_type proxy
# excitement maps to solution purpose most commonly
condition=lambda seg: seg.segment_type == "solution",

# Option C: RuleContext
# condition=lambda seg, ctx: ctx.emotion_for(seg) == "excitement",
```

**Recommendation**: **Option A** — `emotion_map` dict captured in closure. Simple, zero new infrastructure, preserves exact semantics.

```diff
+ EMOTION_MAP = {"hook":"curiosity","pain_point":"anxiety","solution":"confidence",
+                "social_proof":"trust","cta":"enthusiasm"}
  ...
- condition=lambda seg: seg.emotion == "excitement",
+ condition=lambda seg: EMOTION_MAP.get(seg.segment_type) == "excitement",
```

---

### R2: `climax_push_in` (L596-607)

**Priority**: 160 | **Category**: plot

```python
# CURRENT (V1)
ShotRule(
    name="climax_push_in",
    priority=160,
    category="plot",
    condition=lambda seg: (
        seg.purpose == "solution"                          # ← RENAME
        and seg.emotion in ("excitement", "confidence")    # ← BREAK
    ),
    apply=lambda d, seg: self._set_cam(
        d, "push_in", "solution+excitement→高潮推进"
    ),
)
```

| Field | V1 | V2 | Status |
|---|---|---|---|
| `seg.purpose` | `str` | `seg.segment_type` | RENAME |
| `seg.emotion` | `str` | **DELETED** | BREAK |

**Recommendation**: **Option A** — `emotion_map` closure.

```diff
- condition=lambda seg: (
-     seg.purpose == "solution"
-     and seg.emotion in ("excitement", "confidence")
- ),
+ condition=lambda seg: (
+     seg.segment_type == "solution"
+     and EMOTION_MAP.get(seg.segment_type) in ("excitement", "confidence")
+ ),
```

**Semantic check**: The rule means "if this segment is a solution AND has high-energy emotion → use push_in". With `emotion_map`, `EMOTION_MAP["solution"]` = `"confidence"` — which IS in `("excitement", "confidence")`. ✅ Semantics preserved.

---

### R3: `reversal_whip_pan` (L610-626)

**Priority**: 160 | **Category**: plot

```python
# CURRENT (V1)
ShotRule(
    name="reversal_whip_pan",
    priority=160,
    category="plot",
    condition=lambda seg: (
        seg.purpose == "hook"                              # ← RENAME
        and seg.emotion in ("surprise", "excitement")      # ← BREAK
        and any(
            w in seg.rewritten_text                        # ← RENAME
            for w in ("反转", "反差", "没想到", "竟然",
                       "原来", "其实", "你以为", "千万别")
        )
    ),
    apply=lambda d, seg: self._set_cam(
        d, "whip_pan", "反转剧情→快速摇镜"
    ),
)
```

| Field | V1 | V2 | Status |
|---|---|---|---|
| `seg.purpose` | `str` | `seg.segment_type` | RENAME |
| `seg.emotion` | `str` | **DELETED** | BREAK |
| `seg.rewritten_text` | `str` | `seg.text` | RENAME |

**3 fields affected** — most complex rule.

**Special consideration**: The `rewritten_text` keyword check (`"反转"`, `"没想到"`, etc.) adds semantic disambiguation that `emotion_map` alone cannot replicate. Both the emotion check AND the text check are needed.

```diff
- condition=lambda seg: (
-     seg.purpose == "hook"
-     and seg.emotion in ("surprise", "excitement")
-     and any(
-         w in seg.rewritten_text
-         for w in ("反转", "反差", "没想到", "竟然",
-                    "原来", "其实", "你以为", "千万别")
-     )
- ),
+ condition=lambda seg: (
+     seg.segment_type == "hook"
+     and EMOTION_MAP.get(seg.segment_type) in ("surprise", "excitement")
+     and any(
+         w in seg.text
+         for w in ("反转", "反差", "没想到", "竟然",
+                    "原来", "其实", "你以为", "千万别")
+     )
+ ),
```

**`rewritten_text` semantic preservation**: **REQUIRED**. The keyword check disambiguates "surprise hook" from other hook types. Must rename to `seg.text`. ✅

---

### R4: `reversal_pain_whip_pan` (L629-643)

**Priority**: 155 | **Category**: plot

```python
# CURRENT (V1)
ShotRule(
    name="reversal_pain_whip_pan",
    priority=155,
    category="plot",
    condition=lambda seg: (
        seg.purpose == "pain_point"                        # ← RENAME
        and any(
            w in seg.rewritten_text                        # ← RENAME
            for w in ("反转", "其实", "但不是", "然而", "不过")
        )
    ),
    apply=lambda d, seg: self._set_cam(
        d, "whip_pan", "痛点反转→快速摇镜"
    ),
)
```

| Field | V1 | V2 | Status |
|---|---|---|---|
| `seg.purpose` | `str` | `seg.segment_type` | RENAME |
| `seg.rewritten_text` | `str` | `seg.text` | RENAME |

**No emotion field access** — this rule only checks `purpose` and `rewritten_text`. Only field renames needed.

```diff
- condition=lambda seg: (
-     seg.purpose == "pain_point"
-     and any(
-         w in seg.rewritten_text
-         for w in ("反转", "其实", "但不是", "然而", "不过")
-     )
- ),
+ condition=lambda seg: (
+     seg.segment_type == "pain_point"
+     and any(
+         w in seg.text
+         for w in ("反转", "其实", "但不是", "然而", "不过")
+     )
+ ),
```

**`rewritten_text` semantic preservation**: **REQUIRED**. `seg.rewritten_text` → `seg.text`. ✅

---

### R5: `curiosity_zoom_in` (L646-654)

**Priority**: 140 | **Category**: emotion

```python
# CURRENT (V1)
ShotRule(
    name="curiosity_zoom_in",
    priority=140,
    category="emotion",
    condition=lambda seg: seg.emotion == "curiosity",     # ← BREAK
    apply=lambda d, seg: self._set_cam(
        d, "zoom_in", "curiosity→推近制造悬念"
    ),
)
```

| Field | V1 | V2 | Status |
|---|---|---|---|
| `seg.emotion` | `str` | **DELETED** | BREAK |

```diff
- condition=lambda seg: seg.emotion == "curiosity",
+ condition=lambda seg: EMOTION_MAP.get(seg.segment_type) == "curiosity",
```

**Semantic check**: `EMOTION_MAP["hook"]` = `"curiosity"` ✅

---

### R6: `anxiety_handheld` (L657-665)

**Priority**: 140 | **Category**: emotion

```python
# CURRENT (V1)
condition=lambda seg: seg.emotion == "anxiety",           # ← BREAK
```

```diff
- condition=lambda seg: seg.emotion == "anxiety",
+ condition=lambda seg: EMOTION_MAP.get(seg.segment_type) == "anxiety",
```

**Semantic check**: `EMOTION_MAP["pain_point"]` = `"anxiety"` ✅

---

### R7: `trust_static` (L668-676)

**Priority**: 140 | **Category**: emotion

```python
# CURRENT (V1)
condition=lambda seg: seg.emotion == "trust",             # ← BREAK
```

```diff
- condition=lambda seg: seg.emotion == "trust",
+ condition=lambda seg: EMOTION_MAP.get(seg.segment_type) == "trust",
```

**Semantic check**: `EMOTION_MAP["social_proof"]` = `"trust"` ✅

---

### R8: `enthusiasm_zoom_out` (L679-687)

**Priority**: 140 | **Category**: emotion

```python
# CURRENT (V1)
condition=lambda seg: seg.emotion == "enthusiasm",        # ← BREAK
```

```diff
- condition=lambda seg: seg.emotion == "enthusiasm",
+ condition=lambda seg: EMOTION_MAP.get(seg.segment_type) == "enthusiasm",
```

**Semantic check**: `EMOTION_MAP["cta"]` = `"enthusiasm"` ✅

---

### R9: `long_excitement_tracking` (L736-748)

**Priority**: 165 | **Category**: emotion

```python
# CURRENT (V1)
ShotRule(
    name="long_excitement_tracking",
    priority=165,
    category="emotion",
    condition=lambda seg: (
        seg.duration > 3.0                                 # ← RENAME
        and seg.emotion == "excitement"                    # ← BREAK
        and seg.purpose != "solution"                      # ← RENAME
    ),
    apply=lambda d, seg: self._set_cam(
        d, "tracking", "长段excitement→跟拍保持动感"
    ),
)
```

| Field | V1 | V2 | Status |
|---|---|---|---|
| `seg.duration` | `float` | `seg.duration_sec` | RENAME |
| `seg.emotion` | `str` | **DELETED** | BREAK |
| `seg.purpose` | `str` | `seg.segment_type` | RENAME |

**3 fields affected**.

```diff
- condition=lambda seg: (
-     seg.duration > 3.0
-     and seg.emotion == "excitement"
-     and seg.purpose != "solution"
- ),
+ condition=lambda seg: (
+     seg.duration_sec > 3.0
+     and EMOTION_MAP.get(seg.segment_type) == "excitement"
+     and seg.segment_type != "solution"
+ ),
```

**Semantic check**: `EMOTION_MAP` has no entry mapping to `"excitement"` except via custom overrides. The default map "hook":"curiosity", "solution":"confidence" means this rule would NEVER trigger under default emotion_map. This is a **semantic regression** — the rule relied on the ability to set per-segment emotion ≠ segment_type default.

> ⚠️ **PARTIAL LOSS**: If the original pipeline assigned `emotion="excitement"` to a hook segment (e.g., excitement mode in text_rewrite.py: `emotion_map["hook"] = "excitement"`), the default `EMOTION_MAP` cannot capture this. The emotion_map must be **parameterized from the pipeline context**, not hardcoded.

---

### R10-R13: Purpose-only and Text-trigger Rules — No Emotion Dependency

These rules access `seg.purpose` and `seg.rewritten_text` but NOT `seg.emotion`. They are **not DEPENDENCY BREAKs** — only field renames needed.

#### R10: `purpose_hook_closeup` (L690-698)

```diff
- condition=lambda seg: seg.purpose == "hook",
+ condition=lambda seg: seg.segment_type == "hook",
```

#### R11: `purpose_pain_medium` (L701-709)

```diff
- condition=lambda seg: seg.purpose == "pain_point",
+ condition=lambda seg: seg.segment_type == "pain_point",
```

#### R12: `purpose_solution_product` (L712-720)

```diff
- condition=lambda seg: seg.purpose == "solution",
+ condition=lambda seg: seg.segment_type == "solution",
```

#### R13: `purpose_cta_closeup` (L723-731)

```diff
- condition=lambda seg: seg.purpose == "cta",
+ condition=lambda seg: seg.segment_type == "cta",
```

#### R14: `text_contrast_tag` (L751-757) — `rewritten_text` rename only

```diff
- condition=lambda seg: "对比" in seg.rewritten_text,
+ condition=lambda seg: "对比" in seg.text,
```

#### R15: `text_data_tag` (L760-769) — `rewritten_text` rename only

```diff
- condition=lambda seg: (
-     "数据" in seg.rewritten_text
-     or "%" in seg.rewritten_text
-     or bool(re.search(r"\d+%", seg.rewritten_text))
- ),
+ condition=lambda seg: (
+     "数据" in seg.text
+     or "%" in seg.text
+     or bool(re.search(r"\d+%", seg.text))
+ ),
```

---

## Classification Matrix

| # | Rule | `seg.emotion` | `seg.purpose` | `seg.duration` | `seg.rewritten_text` | DEPENDENCY BREAK? |
|---|---|---|---|---|---|---|
| R1 | emotion_shake | BREAK | — | — | — | **YES** |
| R2 | climax_push_in | BREAK | RENAME | — | — | **YES** |
| R3 | reversal_whip_pan | BREAK | RENAME | — | RENAME | **YES** |
| R4 | reversal_pain_whip | — | RENAME | — | RENAME | No (rename only) |
| R5 | curiosity_zoom_in | BREAK | — | — | — | **YES** |
| R6 | anxiety_handheld | BREAK | — | — | — | **YES** |
| R7 | trust_static | BREAK | — | — | — | **YES** |
| R8 | enthusiasm_zoom_out | BREAK | — | — | — | **YES** |
| R9 | long_excitement | BREAK | RENAME | RENAME | — | **YES** |
| R10 | purpose_hook_closeup | — | RENAME | — | — | No |
| R11 | purpose_pain_medium | — | RENAME | — | — | No |
| R12 | purpose_solution_product | — | RENAME | — | — | No |
| R13 | purpose_cta_closeup | — | RENAME | — | — | No |
| R14 | text_contrast_tag | — | — | — | RENAME | No |
| R15 | text_data_tag | — | — | — | RENAME | No |

**9 rules have DEPENDENCY BREAK** (emotion field deletion). **6 rules** need field renames only.

---

## Recommended Implementation

### Step 1: Add `EMOTION_MAP` constant

```python
# storyboard.py — module-level constant, after imports
SEGMENT_TYPE_EMOTION_MAP: dict[str, str] = {
    "hook": "curiosity",
    "pain_point": "anxiety",
    "solution": "confidence",
    "social_proof": "trust",
    "cta": "enthusiasm",
}
```

### Step 2: Make `_build_default_rules` accept optional override

```python
def _build_default_rules(
    self,
    emotion_map: dict[str, str] | None = None,
) -> list[ShotRule]:
    emap = emotion_map or SEGMENT_TYPE_EMOTION_MAP
    # ... use emap in lambdas instead of seg.emotion
```

### Step 3: Make `_build_scene` inject emotion into directive

```python
def _build_scene(self, segment: ScriptSegment, scene_id: int) -> ShotSpec:
    directive = self._default_directive(segment)
    # Inject emotion from map into directive for apply() methods
    directive.emotion = SEGMENT_TYPE_EMOTION_MAP.get(
        segment.segment_type, "neutral"
    )
    # ... rule chain unchanged (apply can read directive.emotion)
```

### Step 4: Patch all 9 BREAK rules

```diff
- condition=lambda seg: seg.emotion == "excitement",
+ condition=lambda seg: emap.get(seg.segment_type) == "excitement",

- condition=lambda seg: seg.duration > 3.0 and seg.emotion == "excitement" and seg.purpose != "solution",
+ condition=lambda seg: seg.duration_sec > 3.0 and emap.get(seg.segment_type) == "excitement" and seg.segment_type != "solution",
```

### Step 5: Full unified diff

```diff
# === storyboard.py ===

+# Module-level default emotion map
+SEGMENT_TYPE_EMOTION_MAP: dict[str, str] = {
+    "hook": "curiosity",
+    "pain_point": "anxiety",
+    "solution": "confidence",
+    "social_proof": "trust",
+    "cta": "enthusiasm",
+}
+

 class StoryboardBuilder:
+    def __init__(self, emotion_map: dict[str, str] | None = None) -> None:
+        self.emotion_map = emotion_map or SEGMENT_TYPE_EMOTION_MAP

-    def _build_default_rules(self) -> list[ShotRule]:
+    def _build_default_rules(self) -> list[ShotRule]:
+        emap = self.emotion_map  # captured in closure below

         rules: list[ShotRule] = [
             # ── 时长规则 ──
             ShotRule(
                 name="duration_close_up",
                 priority=200,
                 category="duration",
-                condition=lambda seg: 0 < seg.duration <= 2.0,
+                condition=lambda seg: 0 < seg.duration_sec <= 2.0,
                 ...
             ),
             ShotRule(
                 name="duration_medium",
                 priority=190,
                 category="duration",
-                condition=lambda seg: 3.0 <= seg.duration <= 5.0,
+                condition=lambda seg: 3.0 <= seg.duration_sec <= 5.0,
                 ...
             ),
             ShotRule(
                 name="duration_wide",
                 priority=180,
                 category="duration",
-                condition=lambda seg: seg.duration > 5.0,
+                condition=lambda seg: seg.duration_sec > 5.0,
                 apply=lambda d, seg: self._set_shot(
-                    d, "wide" if seg.purpose != "solution" else "product_show",
+                    d, "wide" if seg.segment_type != "solution" else "product_show",
                     "时长>5s，全景/产品展示"
                 ),
             ),

             # ── 情绪规则 — excitement → shake ─────────────────
             ShotRule(
                 name="emotion_shake",
                 priority=170,
                 category="emotion",
-                condition=lambda seg: seg.emotion == "excitement",
+                condition=lambda seg: emap.get(seg.segment_type) == "excitement",
                 ...
             ),

             # ── 剧情规则 — 高潮 → push_in ─────────────────────
             ShotRule(
                 name="climax_push_in",
                 priority=160,
                 category="plot",
                 condition=lambda seg: (
-                    seg.purpose == "solution"
-                    and seg.emotion in ("excitement", "confidence")
+                    seg.segment_type == "solution"
+                    and emap.get(seg.segment_type) in ("excitement", "confidence")
                 ),
                 ...
             ),

             # ── 剧情规则 — 反转 → whip_pan ────────────────────
             ShotRule(
                 name="reversal_whip_pan",
                 priority=160,
                 category="plot",
                 condition=lambda seg: (
-                    seg.purpose == "hook"
-                    and seg.emotion in ("surprise", "excitement")
+                    seg.segment_type == "hook"
+                    and emap.get(seg.segment_type) in ("surprise", "excitement")
                     and any(
-                        w in seg.rewritten_text
+                        w in seg.text
                         for w in ("反转", "反差", "没想到", "竟然",
                                    "原来", "其实", "你以为", "千万别")
                     )
                 ),
                 ...
             ),

             # ── 反转检测：pain_point 中也有反转 ────────────────
             ShotRule(
                 name="reversal_pain_whip_pan",
                 priority=155,
                 category="plot",
                 condition=lambda seg: (
-                    seg.purpose == "pain_point"
+                    seg.segment_type == "pain_point"
                     and any(
-                        w in seg.rewritten_text
+                        w in seg.text
                         for w in ("反转", "其实", "但不是", "然而", "不过")
                     )
                 ),
                 ...
             ),

             # ── 情绪规则 — curiosity → zoom_in ─────────────────
             ShotRule(
                 name="curiosity_zoom_in",
                 priority=140,
                 category="emotion",
-                condition=lambda seg: seg.emotion == "curiosity",
+                condition=lambda seg: emap.get(seg.segment_type) == "curiosity",
                 ...
             ),

             # ── 情绪规则 — anxiety → handheld ──────────────────
             ShotRule(
                 name="anxiety_handheld",
                 priority=140,
                 category="emotion",
-                condition=lambda seg: seg.emotion == "anxiety",
+                condition=lambda seg: emap.get(seg.segment_type) == "anxiety",
                 ...
             ),

             # ── 情绪规则 — trust → static ──────────────────────
             ShotRule(
                 name="trust_static",
                 priority=140,
                 category="emotion",
-                condition=lambda seg: seg.emotion == "trust",
+                condition=lambda seg: emap.get(seg.segment_type) == "trust",
                 ...
             ),

             # ── 情绪规则 — enthusiasm → zoom_out ───────────────
             ShotRule(
                 name="enthusiasm_zoom_out",
                 priority=140,
                 category="emotion",
-                condition=lambda seg: seg.emotion == "enthusiasm",
+                condition=lambda seg: emap.get(seg.segment_type) == "enthusiasm",
                 ...
             ),

             # ── purpose 规则 (4 rules) — purpose→segment_type ─
-            condition=lambda seg: seg.purpose == "hook",
+            condition=lambda seg: seg.segment_type == "hook",
-            condition=lambda seg: seg.purpose == "pain_point",
+            condition=lambda seg: seg.segment_type == "pain_point",
-            condition=lambda seg: seg.purpose == "solution",
+            condition=lambda seg: seg.segment_type == "solution",
-            condition=lambda seg: seg.purpose == "cta",
+            condition=lambda seg: seg.segment_type == "cta",

             # ── 时长-情绪复合规则 — 长段 excitement → tracking ──
             ShotRule(
                 name="long_excitement_tracking",
                 priority=165,
                 category="emotion",
                 condition=lambda seg: (
-                    seg.duration > 3.0
-                    and seg.emotion == "excitement"
-                    and seg.purpose != "solution"
+                    seg.duration_sec > 3.0
+                    and emap.get(seg.segment_type) == "excitement"
+                    and seg.segment_type != "solution"
                 ),
                 ...
             ),

             # ── 文案触发 — rewritten_text→text ────────────────
-            condition=lambda seg: "对比" in seg.rewritten_text,
+            condition=lambda seg: "对比" in seg.text,
-            condition=lambda seg: (
-                "数据" in seg.rewritten_text
-                or "%" in seg.rewritten_text
-                or bool(re.search(r"\d+%", seg.rewritten_text))
-            ),
+            condition=lambda seg: (
+                "数据" in seg.text
+                or "%" in seg.text
+                or bool(re.search(r"\d+%", seg.text))
+            ),
```

---

## Risk Assessment

| Risk | Detail |
|---|---|
| **R9 semantic regression** | `long_excitement_tracking` uses `emotion="excitement"` which has NO default mapping. Rule may never trigger with default `EMOTION_MAP`. Needs pipeline to override `emotion_map` when excitement mode is active. |
| **R1 semantic regression** | Same — `emotion_shake` checks for "excitement". Must be paired with pipeline context that sets `emotion_map["hook"] = "excitement"` during excitement mode. |
| **R2 edge case** | `climax_push_in` checks `emotion in ("excitement","confidence")`. Default map has `"solution":"confidence"` which passes. ✅ |

### Pipeline Integration Required

When `text_rewrite.py` sets excitement mode (`is_excitement_mode=True`), the `emotion_map` must be updated:

```python
# In ScriptGenerationPipeline.stage3_storyboard():
if rewrite_output.metadata.get("is_excitement_mode"):
    emotion_map = {**SEGMENT_TYPE_EMOTION_MAP, "hook": "excitement", "solution": "excitement"}
else:
    emotion_map = SEGMENT_TYPE_EMOTION_MAP

builder = StoryboardBuilder(emotion_map=emotion_map)
```
