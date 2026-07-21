# Module Dependency Report

> Generated: 2026-06-16
> Scope: `src/rewriter/` all `.py` files

---

## 1. 模块依赖图

```
                    ┌─────────────────┐
                    │   __init__.py   │
                    │  (V1 导出)       │
                    └───────┬─────────┘
                            │ imports from:
            ┌───────────────┼───────────────────┐
            ▼               ▼                    ▼
    ┌──────────────┐  ┌───────────┐  ┌──────────────────┐
    │  models.py   │  │templates.py│  │   llm_client.py  │
    │  (V1 模型)   │  │ (独立模块) │  │   (独立模块)      │
    └──────┬───────┘  └───────────┘  └──────────────────┘
           │ imported by:
    ┌──────┼──────────┬──────────────┬──────────────┐
    ▼      ▼          ▼              ▼              ▼
┌────────┐┌────────┐┌──────────┐┌──────────┐┌──────────────┐
│struct_ ││prompt_ ││text_     ││storyboard││ asset_query  │
│parser  ││builder ││rewrite   ││.py       ││ .py          │
│.py     ││.py     ││.py       ││(V1)      ││(V2/半升级)    │
│(V1)    ││(V1)    ││(V1)      ││          ││              │
└────────┘└────────┘└──────────┘└──────────┘└──────────────┘
                                           │
                          ┌────────────────┘
                          ▼
                  ┌──────────────┐
                  │ script_gen.py│
                  │   (V2/损坏)  │
                  └──────────────┘
                          │ imports from:
            ┌─────────────┼───────────────────┐
            ▼             ▼                   ▼
    ┌──────────────┐ ┌──────────┐ ┌──────────────────┐
    │ models.py    │ │text_rewrite│ │ structure_parser │
    │ (V2 引用)    │ │.py        │ │ .py              │
    └──────────────┘ └──────────┘ └──────────────────┘

    ┌──────────────────────────────────────────┐
    │          models_v2.py (恢复)             │
    │          独立文件，未被任何模块 import    │
    └──────────────────────────────────────────┘
```

---

## 2. 逐文件 Import 清单

### `__init__.py`
```python
from .models import (                          # L54
    ExplosivePoint, RewriteSegment,
    StoryboardScene, RewriteResult,
)
from .structure_parser import (                # L62
    StructureParser, extract_explosive_points,
)
from .templates import (ScriptTemplate, ...)   # L68  (15 names)
from .llm_client import (generate, ...)        # L86  (4 names)
```
> **Missing from V2 perspective**: No import of `RewriteConfig`, `PipelineContext`, `ViralReport`, `RewriteOutput`, `Storyboard`, `ShotSpec`, `AssetQuery`, `AssetMatch`, `ScriptSegment`, `ViralHighlight`, `RewriteRequest`.

---

### `models.py` (V1)
```python
import json                                     # L28
from dataclasses import dataclass, field, asdict # L29
from pathlib import Path                        # L30
from typing import Any, ClassVar, Optional      # L31
from loguru import logger                       # L33
```
> **No sibling imports** — models.py 是底层定义模块，不依赖其他 rewriter 模块。

---

### `models_v2.py` (V2 恢复)
```python
import json                                     # L21
from dataclasses import dataclass, field, asdict # L22
from pathlib import Path                        # L23
from typing import Any, Optional                # L24
from loguru import logger                       # L26
```
> **No sibling imports** — 独立文件，未被任何模块 import。

---

### `structure_parser.py` (V1)
```python
import json, re                                 # L32-33
from collections import Counter                 # L34
from pathlib import Path                        # L35
from typing import Any                          # L36
from loguru import logger                       # L38
from .models import ExplosivePoint              # L40
```

---

### `prompt_builder.py` (V1)
```python
from dataclasses import dataclass, field        # L40
from typing import Any                          # L41
from loguru import logger                       # L43
from .models import ExplosivePoint              # L45
```

---

### `text_rewrite.py` (V1)
```python
import random, re                               # L33-34
from dataclasses import dataclass, field        # L35
from typing import Any, Callable, Optional, Protocol  # L36
from loguru import logger                       # L38
from .models import (                           # L40
    ExplosivePoint, RewriteResult,
    RewriteSegment, StoryboardScene,
)
```

---

### `storyboard.py` (V1)
```python
import re                                       # L43
from dataclasses import dataclass, field        # L44
from typing import Any, Callable, Optional, Protocol  # L45
from loguru import logger                       # L47
from .models import RewriteSegment, StoryboardScene  # L49
```

---

### `asset_query.py` (V2/半升级)
```python
from dataclasses import dataclass, field        # L21
from pathlib import Path                        # L22
from typing import Any, Optional                # L23
from loguru import logger                       # L25
from .models import (                           # L27
    AssetMatch, AssetQuery, ShotSpec, Storyboard,
)
```
> **CRITICAL**: Import 的 4 个类 `AssetMatch`, `AssetQuery`, `ShotSpec`, `Storyboard` 在 V1 `models.py` 中**不存在**。它们存在于 `models_v2.py` 中。

---

### `script_gen.py` (V2 — 损坏)
```python
import argparse, json, sys                      # L34-36
from pathlib import Path                        # L37
from typing import Any, Optional                # L38
from loguru import logger                       # L40
from .models import (                           # L42-47
    RewriteRequest, RewriteResult,
    Storyboard, AssetQuery,
)
from .structure_parser import (                 # L49-52
    StructureParser, extract_viral_highlights,
)
from .text_rewrite import (                     # L53
    TextRewriter, rewrite_viral_report,
)
from .storyboard import (                       # L54
    StoryboardBuilder, StoryboardRenderer, build_storyboard,
)
from .asset_query import (                      # L55
    AssetQueryGenerator, search_and_backfill,
)
```
> **CRITICAL (4 缺失 imports)**:
> - `RewriteRequest`, `Storyboard`, `AssetQuery` — 在 V1 `models.py` 不存在
> - `extract_viral_highlights` — 在 `structure_parser.py` 不存在 (实际函数: `extract_explosive_points`)
> - `rewrite_viral_report` — 在 `text_rewrite.py` 不存在 (实际函数: `rewrite_report`)
> - `StoryboardRenderer`, `build_storyboard` — 在 `storyboard.py` 不存在 (实际函数: `build_storyboard_scenes`)
> - **缺失的 import (使用但未导入)**: `RewriteConfig` (L79, L88), `PipelineContext` (L90), `ViralReport` (L217), `RewriteOutput` (L244)

---

### `templates.py` (V1)
```python
from dataclasses import dataclass, field        # L19
from typing import Any, Optional                # L20
from loguru import logger                       # L22
```
> **No sibling imports** — 纯模板数据，独立模块。

---

### `llm_client.py` (V1)
```python
import json                                     # L19
from abc import ABC, abstractmethod             # L20
from typing import Optional                     # L21
from loguru import logger                       # L23
```
> **No sibling imports** — LLM 后端封装，独立模块。

---

## 3. 依赖矩阵

| 模块 | models (V1) | models_v2 | struct_parser | prompt_builder | text_rewrite | storyboard | asset_query | script_gen | templates | llm_client |
|---|---|---|---|---|---|---|---|---|---|---|
| **models.py** | — | — | — | — | — | — | — | — | — | — |
| **models_v2.py** | — | — | — | — | — | — | — | — | — | — |
| **structure_parser.py** | ✓ | — | — | — | — | — | — | — | — | — |
| **prompt_builder.py** | ✓ | — | — | — | — | — | — | — | — | — |
| **text_rewrite.py** | ✓ | — | — | — | — | — | — | — | — | — |
| **storyboard.py** | ✓ | — | — | — | — | — | — | — | — | — |
| **asset_query.py** | ✓ | — | — | — | — | — | — | — | — | — |
| **script_gen.py** | ✓ | — | ✓ | — | ✓ | ✓ | ✓ | — | — | — |
| **templates.py** | — | — | — | — | — | — | — | — | — | — |
| **llm_client.py** | — | — | — | — | — | — | — | — | — | — |
| **__init__.py** | ✓ | — | ✓ | — | — | — | — | — | ✓ | ✓ |

### 图例
- ✓ = 导入此模块
- — = 不依赖此模块

### 关键发现

1. **`models_v2.py` 孤立**: 12 个 V2 类已恢复但**零 import** — 没有任何模块导入它。
2. **`asset_query.py` 断裂**: 从 `models.py` (V1) 导入 V2 类名 → `ImportError`。
3. **`script_gen.py` 断裂**: 4 个 import 指向不存在的符号 + 8 个使用但未导入的类。
