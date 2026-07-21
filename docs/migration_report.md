# V1 → V2 Migration Report

> Generated: 2026-06-16
> Source: static reverse-engineering of `src/rewriter/models.py` (V1) and `src/rewriter/models_v2.py` (V2)
> V2 primary evidence: `script_gen.py`, `asset_query.py`

---

## 新增类

| V2 Class | V1 Equivalent | Purpose |
|---|---|---|
| `RewriteConfig` | *(none)* | 流水线全局配置（nick, style, LLM开关, 输出路径） |
| `PipelineContext` | *(none)* | 4 阶段流水线状态容器，持有各阶段产出 + 错误列表 |
| `ViralReport` | *(none)* | 爆点提取阶段（Stage1）产出聚合容器 |
| `RewriteOutput` | *(none)* | 文案改写阶段（Stage2）产出对象 |
| `Storyboard` | *(none — V1 同名但结构不同)* | 分镜表容器（shots 列表 + 全局样式） |
| `RewriteRequest` | *(none)* | API 请求封装（EVIDENCE_NOT_FOUND — 仅 import 无使用） |

---

## 删除类 / 重命名类

| V1 Class | V2 Class | 变更类型 | 说明 |
|---|---|---|---|
| `ExplosivePoint` | `ViralHighlight` | **重命名** | 字段名不变（type/score/evidence），语义从"爆点"升级为"爆款基因" |
| `RewriteSegment` | `ScriptSegment` | **重命名 + 字段裁剪** | 详见下方字段变化表 |
| `StoryboardScene` | `ShotSpec` | **重命名 + 字段扩展** | 详见下方字段变化表 |
| *(none — V1 同名)* | `Storyboard` | **重构** | V1 Storyboard 聚合了所有输出；V2 拆分为 RewriteOutput + Storyboard + RewriteResult |
| *(none — V1 同名)* | `RewriteResult` | **角色变化** | V1 是唯一最终输出；V2 中角色弱化为可选聚合层（script_gen.py 导入但未使用） |

---

## 字段变化

### 1. ExplosivePoint → ViralHighlight

| V1 Field | V2 Field | Change |
|---|---|---|
| `type: str` | `type: str` | 不变 |
| `score: float` | `score: float` | 不变 |
| `evidence: str` | `evidence: str` | 不变 |

> **注意**: V 1 ExplosivePoint 在 V2 被重命名为 ViralHighlight，字段完全一致。但 V2 `script_gen.py` 从不访问 ViralHighlight 的单个属性（仅通过 `len(viral_report.highlights)` 访问列表长度）。字段保留是基于 V1 推断，V2 层面 confidence=LOW。

---

### 2. RewriteSegment → ScriptSegment

| V1 Field | V2 Field | Change |
|---|---|---|
| `index: int` | — | **删除** |
| `start: float` | — | **删除** |
| `end: float` | — | **删除** |
| `original_text: str` | — | **删除** |
| `rewritten_text: str` | `text: str` | **重命名** |
| `emotion: str` | — | **删除** |
| `purpose: str` | `segment_type: str` | **重命名** |
| — | `keywords: list[str]` | **新增** |
| — | `duration_sec: float` | **新增**（V1 是 @property 从 end-start 计算） |

**迁移操作**:
```python
# V1 → V2 映射
ScriptSegment(
    text=old.rewritten_text,
    duration_sec=old.duration,       # V1 @property
    segment_type=old.purpose,
    keywords=[],                      # V1 无此字段
)
```

---

### 3. StoryboardScene → ShotSpec

| V1 Field | V2 Field | Change |
|---|---|---|
| `scene_id: int` | `shot_id: int` | **重命名** |
| `duration: float` | `duration_sec: float` | **重命名** |
| `shot_type: str` | `shot_type: str` | 不变 |
| `camera_movement: str` | `camera_motion: str` | **重命名** |
| `subtitle: str` | — | **删除**（EVIDENCE_NOT_FOUND in V2） |
| `asset_query: str` | `keywords_for_asset_search: list[str]` | **类型变化**: str → list[str]，语义从单个查询字符串变为关键词列表 |
| `emotion: str` | `emotion_target: str` | **重命名** |
| — | `asset_path: str` | **新增**（素材匹配回填字段） |
| — | `asset_fallback: str` | **新增**（备选素材路径） |
| — | `scene_description: str` | **新增**（场景描述） |
| — | `color_temp: str` | **新增**（色调） |
| — | `composition: str` | **新增**（构图） |

**迁移操作**:
```python
# V1 → V2 映射
ShotSpec(
    shot_id=old.scene_id,
    duration_sec=old.duration,
    shot_type=old.shot_type,
    camera_motion=old.camera_movement,
    emotion_target=old.emotion,
    keywords_for_asset_search=old.asset_query.split(),
    asset_path="",
    asset_fallback="",
    scene_description="",
    color_temp="neutral",
    composition="center",
)
```

---

### 4. V1 RewriteResult → V2 RewriteOutput + RewriteResult

**V1 RewriteResult** 是唯一最终输出，聚合了文案+分镜+元数据。
**V2** 将职责拆分为三个层次：

| 层次 | V2 Class | 对应 V1 字段 |
|---|---|---|
| Stage2 产出 | `RewriteOutput` | title, hook, segments (类型变 ScriptSegment) |
| Stage3 产出 | `Storyboard` | *(V1 无独立对应，storyboard 数据在 RewriteResult.storyboard 中)* |
| 最终聚合 | `RewriteResult` | title, hook, style, segments, storyboard, metadata |

**V2 RewriteOutput 新增字段**（V1 RewriteResult 无）:
- `full_text: str`
- `total_chars: int`
- `rewrite_method: str`
- `original_structure_profile: dict[str, float]`
- `speech_rate_chars_per_sec: float`

**V1 RewriteResult.segments** 类型: `list[RewriteSegment]` → **V2**: `list[ScriptSegment]`
**V1 RewriteResult.storyboard** 类型: `list[StoryboardScene]` → **V2**: `Storyboard` (对象，含 shots 列表)

---

### 5. V1 AssetQuery → V2 AssetQuery

**字段完全一致，无变化。**

| Field | Type | Status |
|---|---|---|
| `shot_id` | `int` | 不变 |
| `keywords` | `list[str]` | 不变 |
| `media_types` | `list[str]` | 不变 |
| `min_duration_sec` | `float` | 不变 |
| `color_palette` | `list[str]` | 不变 |
| `composition_hint` | `str` | 不变 |
| `search_mode` | `str` | 不变 |
| `top_k` | `int` | 不变 |

---

### 6. V1 AssetMatch → V2 AssetMatch

**字段完全一致，无变化。**

| Field | Type | Status |
|---|---|---|
| `query` | `AssetQuery` | 不变 |
| `file_path` | `str` | 不变 |
| `score` | `float` | 不变 |
| `media_type` | `str` | 不变 |
| `duration_sec` | `float` | 不变 |
| `resolution` | `str` | 不变 |
| `source` | `str` | 不变 |
| `thumbnail_path` | `str` | 不变 |

---

## 接口变化

### V1 流水线（当前可运行）

```
report.json
    │
    ▼  structure_parser.parse()          → list[ExplosivePoint]
    │
    ▼  text_rewrite.rewrite()            → RewriteResult (含 segments + storyboard)
    │
    ▼  storyboard.build(segments)        → list[StoryboardScene]
    │
    ▼  asset_query.search_and_backfill() → StoryboardScene.asset_path 回填
```

### V2 流水线（script_gen.py 期望）

```
report.json
    │
    ▼  StructureParser.parse()                 → ViralReport
    │
    ▼  TextRewriter.rewrite(viral_report, ...) → RewriteOutput
    │
    ▼  StoryboardBuilder.build(viral, output)  → Storyboard
    │
    ▼  AssetQueryGenerator.search_all()        → list[AssetMatch]
    │       ↓ backfill_assets()
    │  Storyboard (with ShotSpec.asset_path)
    │
    ▼  StoryboardRenderer.save_all()           → storyboard.json + .html
```

### 新增接口

| V2 Component | V1 Equivalent | Change |
|---|---|---|
| `PipelineContext` | *(none)* | 新增流水线状态管理 |
| `ScriptGenerationPipeline.run()` | *(none)* | 新增端到端编排 |
| `StoryboardRenderer` | *(none — 在 V1 storyboard.py 中被删除)* | 新增 HTML/JSON 渲染 |
| `RewriteConfig` | *(none)* | 新增配置对象 |
| `RewriteRequest` | *(none)* | 新增 API 请求封装（未使用） |

---

## 兼容风险

### HIGH RISK

| Risk | Detail |
|---|---|
| **模块级 Breaking Change** | `models.py` (V1) 与 `models_v2.py` (V2) 导出的类名完全不同，无法共存于同一 `__init__.py` |
| **RewriteSegment → ScriptSegment** | `text_rewrite.py` (V1) 大量使用 `RewriteSegment`，迁移需全量替换 |
| **StoryboardScene → ShotSpec** | `storyboard.py` (V1) 使用 `StoryboardScene`，迁移需全量替换 |
| **拼写差异** | `camera_movement` → `camera_motion`，`emotion` → `emotion_target` — 静默 bug 风险（Python 不会报错，字段值变为默认值） |

### MEDIUM RISK

| Risk | Detail |
|---|---|
| **V1 RewriteResult 拆分** | V1 中 `RewriteResult` 同时承载文案+分镜；V2 中 `RewriteOutput` 只承载文案，`Storyboard` 承载分镜。现有代码若依赖 `result.segments + result.storyboard` 在同一对象上，需重构 |
| **storyboard 类型变化** | V1: `list[StoryboardScene]` → V2: `Storyboard` 对象（含 `.shots` 属性）。迭代 `for scene in storyboard:` 需改为 `for shot in storyboard.shots:` |
| **PipelineContext 引入** | V1 无全局状态对象，各阶段独立调用。V2 强制使用 `PipelineContext` 传递状态，调用方需适配 |

### LOW RISK

| Risk | Detail |
|---|---|
| `AssetQuery` / `AssetMatch` 无变化 | 素材搜索层向后兼容，无需迁移 |
| `ViralHighlight` 字段对齐 | 字段名与 V1 `ExplosivePoint` 完全一致，迁移成本低 |
| `RewriteRequest` 未使用 | V2 导入但未集成，当前无影响 |

---

## 需要修改的 import

### `script_gen.py` (V2 — 当前 import 不完整)

当前:
```python
from .models import (
    RewriteRequest,
    RewriteResult,
    Storyboard,
    AssetQuery,
)
```

**缺失的 import**（类型注解和构造函数使用但未导入）:
```python
from .models_v2 import (
    AssetQuery,
    AssetMatch,          # ctx.asset_matches 类型
    PipelineContext,     # L90 构造, L136 返回类型
    RewriteConfig,       # L79 类型注解, L88 构造
    RewriteOutput,       # L244 返回类型, L280 参数类型
    RewriteRequest,      # (保留)
    RewriteResult,       # (保留)
    ScriptSegment,       # output.segments 子类型 (隐式)
    ShotSpec,            # storyboard.shots 子类型 (隐式)
    Storyboard,          # L281 返回类型, L306 参数类型
    ViralHighlight,      # viral_report.highlights 子类型 (隐式)
    ViralReport,         # L217 返回类型, L239 L277 参数类型
)
```

### `asset_query.py` (V2 — import 指向错误模块)

当前:
```python
from .models import AssetMatch, AssetQuery, ShotSpec, Storyboard
```

修正:
```python
from .models_v2 import AssetMatch, AssetQuery, ShotSpec, Storyboard
```

### `storyboard.py` (V1 — 需迁移到 V2 类型)

当前:
```python
from .models import RewriteSegment, StoryboardScene
```

迁移后:
```python
from .models_v2 import ScriptSegment, ShotSpec, Storyboard
# RewriteSegment → ScriptSegment
# StoryboardScene → ShotSpec
# Storyboard 作为容器被返回
```

### `text_rewrite.py` (V1 — 需迁移到 V2 类型)

当前:
```python
from .models import ExplosivePoint, RewriteResult, RewriteSegment, StoryboardScene
```

迁移后:
```python
from .models_v2 import (
    ViralHighlight,      # ExplosivePoint → ViralHighlight
    ScriptSegment,       # RewriteSegment → ScriptSegment
    ShotSpec,            # StoryboardScene → ShotSpec
    RewriteOutput,       # 新增 — Stage2 产出
    RewriteResult,       # (保留)
)
```

### `structure_parser.py` (V1 — 需迁移)

当前:
```python
from .models import ExplosivePoint
```

迁移后:
```python
from .models_v2 import ViralHighlight, ViralReport
# parse() 返回类型从 list[ExplosivePoint] → ViralReport
```

### `__init__.py`

当前:
```python
from .models import (
    ExplosivePoint, RewriteSegment, StoryboardScene, RewriteResult,
)
```

迁移后（二选一）:
```python
# 选项A: 完全切换到 V2
from .models_v2 import (
    AssetQuery, AssetMatch,
    PipelineContext, RewriteConfig,
    RewriteOutput, RewriteRequest, RewriteResult,
    ScriptSegment, ShotSpec, Storyboard,
    ViralHighlight, ViralReport,
)

# 选项B: V1/V2 共存（过渡期）
from .models import (ExplosivePoint, RewriteSegment, StoryboardScene, RewriteResult)
from .models_v2 import (
    RewriteConfig, PipelineContext,
    ViralReport, ViralHighlight,
    RewriteOutput, ScriptSegment,
    ShotSpec, Storyboard,
    AssetQuery, AssetMatch,
    RewriteRequest,
)
```

---

## 需要修改的函数签名

### `structure_parser.py`

| V1 Signature | V2 Signature |
|---|---|
| `parse(report: dict) -> list[ExplosivePoint]` | `parse(report: dict) -> ViralReport` |
| `extract_explosive_points(report) -> list[ExplosivePoint]` | `extract_viral_highlights(report) -> ViralReport` |

### `text_rewrite.py`

| V1 Signature | V2 Signature |
|---|---|
| `rewrite(report: dict) -> RewriteResult` | `rewrite(viral_report: ViralReport, ...) -> RewriteOutput` |
| `_generate_segments(...) -> list[RewriteSegment]` | `_generate_segments(...) -> list[ScriptSegment]` |
| `_generate_storyboard(...) -> list[StoryboardScene]` | `_generate_storyboard(...) -> list[ShotSpec]` |

### `storyboard.py`

| V1 Signature | V2 Signature |
|---|---|
| `build(segments: list[RewriteSegment]) -> list[StoryboardScene]` | `build(viral_report: ViralReport, rewrite_output: RewriteOutput) -> Storyboard` |
| `_build_scene(seg: RewriteSegment, ...) -> StoryboardScene` | `_build_scene(seg: ScriptSegment, ...) -> ShotSpec` |

### `asset_query.py`

| V1 Signature | V2 Signature |
|---|---|
| `generate_for_storyboard(storyboard: Storyboard) -> list[AssetQuery]` | *(不变)* |
| `search_and_backfill(storyboard: Storyboard) -> Storyboard` | *(不变)* |

---

## 迁移检查清单

- [ ] `models_v2.py` 替换/合并到 `models.py`
- [ ] `structure_parser.py`: `ExplosivePoint` → `ViralHighlight`, `parse()` 返回 `ViralReport`
- [ ] `text_rewrite.py`: `RewriteSegment` → `ScriptSegment`, `StoryboardScene` → `ShotSpec`, 新增 `RewriteOutput`
- [ ] `storyboard.py`: `RewriteSegment` → `ScriptSegment`, `StoryboardScene` → `ShotSpec`, `build()` 签名变更
- [ ] `asset_query.py`: import 路径 `.models` → `.models_v2`（字段一致，不需其他修改）
- [ ] `script_gen.py`: 补全 import 列表（当前缺失 8 个类）
- [ ] `__init__.py`: 更新公共导出
- [ ] 全局 `camera_movement` → `camera_motion` 拼写修正
- [ ] 全局 `emotion` → `emotion_target` 拼写修正
- [ ] 全局 `asset_query: str` → `keywords_for_asset_search: list[str]` 类型适配
- [ ] `storyboard.shots` 迭代模式更新（V1: `for scene in storyboard_list:`；V2: `for shot in storyboard.shots:`）
- [ ] `PipelineContext` 集成到流水线调用方
- [ ] `RewriteConfig` 替代硬编码配置
- [ ] 单元测试更新（V1 round-trip 测试使用旧类名）
