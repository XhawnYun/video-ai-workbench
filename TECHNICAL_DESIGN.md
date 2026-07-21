# 全平台短视频AI运营工作台 — 技术方案设计文档

> 版本: v1.0 | 日期: 2026-05-20 | 状态: 待评审

---

## 目录

1. [总体架构设计](#1-总体架构设计)
2. [模块1：热门内容发现与爬虫引擎](#2-模块1热门内容发现与爬虫引擎)
3. [模块2：多源素材管理中心](#3-模块2多源素材管理中心)
4. [模块3：爆款视频AI拆解引擎](#4-模块3爆款视频ai拆解引擎)
5. [模块4：智能洗稿与重构](#5-模块4智能洗稿与重构)
6. [模块5：自动化剪辑与合成](#6-模块5自动化剪辑与合成)
7. [模块6：发布与投流监控](#7-模块6发布与投流监控)
8. [数据流与存储设计](#8-数据流与存储设计)
9. [关键风险与替代方案](#9-关键风险与替代方案)
10. [开发阶段规划](#10-开发阶段规划)
11. [附录：依赖清单](#11-附录依赖清单)

---

## 1. 总体架构设计

### 1.1 架构图（逻辑视图）

```
┌──────────────────────────────────────────────────────────────────┐
│                    Streamlit Web UI (模块7)                        │
│   选题仪表盘 │ 素材浏览器 │ 拆解报告 │ 分镜编辑器 │ 发布面板        │
└────────────────────────────┬─────────────────────────────────────┘
                             │
              ┌──────────────┴──────────────┐
              │      消息总线 / Pipeline      │
              │   (config.yaml 驱动流程编排)   │
              └──────────────┬──────────────┘
                             │
    ┌────────┬────────┬──────┴──────┬────────┬────────┬────────┐
    │ 模块1  │ 模块2  │   模块3     │ 模块4  │ 模块5  │ 模块6  │
    │ 爬虫   │ 素材库 │   AI拆解    │ 洗稿   │ 剪辑   │ 发布   │
    │ 引擎   │ 管理   │   分析      │ 重构   │ 合成   │ 监控   │
    └───┬────┴───┬────┴─────┬──────┴───┬────┴───┬────┴───┬────┘
        │        │          │           │        │        │
   ┌────┴────────┴──────────┴───────────┴────────┴────────┴────┐
   │                     共享数据层 (SQLite + 文件系统)            │
   │   videos.db  │  assets/  │  analysis/  │  outputs/  │  logs/ │
   └─────────────────────────────────────────────────────────────┘
```

### 1.2 技术选型总览

| 层次 | 选型 | 版本 | 选型理由 |
|------|------|------|----------|
| 语言 | Python | 3.10+ | 生态最完整（爬虫/AI/视频处理） |
| 爬虫引擎 | Playwright + httpx | 1.40+ / 0.27+ | Playwright 反爬能力强于 requests；httpx 用于轻量API请求 |
| 浏览器自动化 | Chromium (via Playwright) | — | 内嵌，无需额外安装 |
| 视频下载 | yt-dlp | 2024.x | 支持 1000+ 站点，持续维护 |
| 视频分析 | PySceneDetect + OpenCV | 0.6+ / 4.9+ | 场景切割+帧分析 |
| 音频转文字 | faster-whisper | 0.10+ | CTranslate2 加速，支持 int8 量化，本地运行 |
| 音频分析 | librosa + demucs | 0.10+ / 4.0+ | BPM检测、人声分离 |
| 图像嵌入 | CLIP (open-clip-torch) | 2.24+ | 中英文多模态嵌入，素材相似度搜索 |
| LLM 接入 | langchain + openai SDK | 0.1+ / 1.0+ | 统一LLM调用接口，兼容本地/云端模型 |
| 视频合成 | MoviePy + FFmpeg | 2.0+ / 6.0+ | 纯代码可控，无GUI依赖 |
| 字幕生成 | pysrt + moviepy | — | SRT字幕渲染到视频 |
| 数据存储 | SQLite + JSON文件 | — | 零配置，单文件，足够本项目使用 |
| Web UI | Streamlit | 1.28+ | 纯Python，快速搭建，支持文件上传和图表 |
| 配置管理 | OmegaConf / YAML | — | 结构化配置，支持继承和覆盖 |
| 任务队列 | Celery + Redis (可选) | — | 仅在大规模部署时需要，单机可跳过 |
| 依赖管理 | pip-tools (pip-compile) | — | 比 Poetry 轻量，适合国内镜像 |

### 1.3 目录结构

```
D:\video-ai-workbench\
├── config.yaml              # 全局配置（平台账号、API Key、路径）
├── requirements.in          # 顶层依赖
├── requirements.txt         # 锁定依赖
├── run_web.py               # Streamlit 入口
├── src/
│   ├── __init__.py
│   ├── config.py            # 配置加载器
│   ├── db.py                # 数据库模型（SQLAlchemy/SQLite）
│   ├── models.py            # ORM 模型定义
│   ├── crawler/             # 模块1：爬虫引擎
│   │   ├── __init__.py
│   │   ├── base.py          # 基类：指纹伪装、重试、限速
│   │   ├── douyin.py        # 抖音爬虫
│   │   ├── xiaohongshu.py   # 小红书爬虫
│   │   ├── downloader.py    # 视频下载器 (yt-dlp封装)
│   │   └── dedup.py         # 去重与增量更新
│   ├── assets/              # 模块2：素材管理
│   │   ├── __init__.py
│   │   ├── indexer.py       # CLIP嵌入索引构建
│   │   ├── searcher.py      # 相似素材搜索
│   │   ├── scanner.py       # 本地素材扫描入库
│   │   └── tagger.py        # 自动打标
│   ├── analyzer/            # 模块3：AI拆解引擎
│   │   ├── __init__.py
│   │   ├── scene.py         # 场景切割与镜头分析
│   │   ├── visual.py        # 画面分析（构图/色彩/运镜）
│   │   ├── audio.py         # 音频分析（BGM/音效/BPM）
│   │   ├── script.py        # 文案分析（Whisper转写+NLP）
│   │   ├── editing.py       # 剪辑节奏分析
│   │   ├── report.py        # 报告生成（JSON + HTML）
│   │   └── radar.py         # 爆款要素雷达图
│   ├── rewriter/            # 模块4：洗稿与重构
│   │   ├── __init__.py
│   │   ├── llm_client.py    # LLM调用封装
│   │   ├── text_rewrite.py  # 文案改写
│   │   ├── script_gen.py    # 分镜脚本生成
│   │   └── storyboard.py    # 分镜表输出（JSON + HTML可视化）
│   ├── editor/              # 模块5：自动化剪辑
│   │   ├── __init__.py
│   │   ├── pipeline.py      # 剪辑流水线
│   │   ├── compose.py       # MoviePy合成引擎
│   │   ├── transition.py    # 转场效果库
│   │   ├── subtitle.py      # 字幕渲染
│   │   ├── audio_mix.py     # 音频混音（BGM+人声+音效）
│   │   ├── filter.py        # 调色滤镜
│   │   └── jianying.py      # 剪映草稿生成（实验性）
│   ├── publisher/           # 模块6：发布与监控
│   │   ├── __init__.py
│   │   ├── douyin_api.py    # 抖音开放平台API
│   │   ├── xhs_api.py       # 小红书开放平台API
│   │   ├── monitor.py       # 数据监测与拉取
│   │   ├── analytics.py     # 投流分析与建议
│   │   └── ad_api.py        # 广告投放API（DOU+/薯条）
│   └── ui/                  # 模块7：Web界面
│       ├── __init__.py
│       ├── app.py           # Streamlit主页
│       ├── pages/           # 各页面
│       │   ├── discovery.py # 选题发现页
│       │   ├── assets.py    # 素材管理页
│       │   ├── analysis.py  # 拆解报告页
│       │   ├── storyboard.py# 分镜编辑页
│       │   └── publish.py   # 发布监控页
│       └── components/      # 可复用UI组件
├── data/                    # 运行时数据
│   ├── videos.db            # SQLite数据库
│   ├── crawler/             # 爬虫输出 (CSV/JSON)
│   ├── downloads/           # 下载的视频
│   └── exports/             # 导出报告
├── assets/                  # 素材库
│   ├── local/               # 本地素材（用户自建）
│   ├── clips/               # 采集的片段
│   ├── bgm/                 # 背景音乐库
│   ├── sfx/                 # 音效库
│   └── templates/           # 模板（字幕样式/转场预设）
├── outputs/                 # 输出
│   ├── videos/              # 生成的视频
│   ├── reports/             # 分析报告
│   └── storyboards/         # 分镜表
└── tests/                   # 测试
    ├── test_crawler.py
    ├── test_analyzer.py
    └── ...
```

---

## 2. 模块1：热门内容发现与爬虫引擎

### 2.1 功能边界

- **输入**：平台选择（抖音/小红书）、领域关键词、对标账号列表、时间范围（7d/30d）
- **输出**：`data/crawler/discovery_<platform>_<date>.csv`，包含视频URL、文案、时长、互动数据
- **不做**：不自动评论、不私信、不注册账号、不绕过付费内容

### 2.2 数据格式

**爬取结果 CSV 字段**：

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `source_platform` | str | douyin / xiaohongshu |
| `video_id` | str | 平台唯一ID |
| `video_url` | str | 视频页面URL |
| `title` | str | 视频标题/文案 |
| `author_id` | str | 作者ID |
| `author_name` | str | 作者昵称 |
| `follower_count` | int | 作者粉丝数 |
| `like_count` | int | 点赞数 |
| `comment_count` | int | 评论数 |
| `share_count` | int | 分享/收藏数 |
| `play_count` | int | 播放量（如有） |
| `duration_sec` | float | 视频时长（秒） |
| `publish_time` | datetime | 发布时间 |
| `tags` | str (JSON) | 话题标签列表 |
| `crawled_at` | datetime | 采集时间 |
| `md5_hash` | str | URL去重哈希 |

### 2.3 技术策略

**抖音爬取策略**（难度高，反爬最强）：
- 推荐方案：Playwright 模拟移动端浏览器（伪装成 iPhone 微信内置浏览器 UA）
- 搜索接口：抖音 Web 版搜索 API（需 Cookie 鉴权），或通过抖音创作者服务中心
- 备选方案：使用第三方数据服务（如新榜、飞瓜数据）API 获取结构化数据
- 反爬措施：`playwright-stealth` 注入反检测脚本，随机化操作间隔（2~8秒），IP轮换（代理池）

**小红书爬取策略**（难度中）：
- 推荐方案：Playwright 模拟移动端 + Cookie 登录态
- 搜索接口：小红书 Web 版搜索 `/api/sns/web/v1/search/notes`
- 反爬措施：小红书对频率敏感，需严格控制 QPS（建议 1req/5s），验证码识别备选（ddddocr）

**通用机制**：
- 所有爬虫继承 `BaseCrawler`，统一实现：限速、重试（指数退避 3次）、日志、UA轮换、Cookie热更新
- 数据增量更新：基于 `md5(url)` 去重，新数据追加，已有数据更新互动指标

### 2.4 关键库

```
playwright>=1.40.0
playwright-stealth>=1.0.6
httpx>=0.27.0
yt-dlp>=2024.1
beautifulsoup4>=4.12
ddddocr>=1.0.5  # 验证码识别(备选)
```

### 2.5 命令行接口（阶段性交付物）

```bash
# 搜索抖音"科技数码"领域近7天热门视频
python -m src.crawler.douyin search --keyword "科技数码" --days 7 --output data/crawler/

# 批量下载已采集的视频
python -m src.crawler.downloader batch --input data/crawler/discovery_douyin_20260520.csv
```

---

## 3. 模块2：多源素材管理中心

### 3.1 功能边界

- **输入**：模块1下载的视频、本地素材库目录、手动上传的临时文件
- **输出**：素材索引数据库 + 相似素材检索API
- **核心能力**：基于 CLIP 的图像/视频帧嵌入，实现"以图搜图/搜视频帧"

### 3.2 数据格式

**素材索引表 (SQLite `assets` 表)**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | int PK | 自增ID |
| `file_path` | str | 绝对路径 |
| `source` | str | crawler / local / manual |
| `media_type` | str | video / image / audio |
| `duration_sec` | float | 时长（视频/音频） |
| `file_size_mb` | float | 文件大小 |
| `resolution` | str | 分辨率 (1920x1080) |
| `tags` | str (JSON) | 自动/手动标签 |
| `clip_embedding` | blob | CLIP嵌入向量（序列化） |
| `scene_category` | str | 场景分类 |
| `color_palette` | str (JSON) | 主色调 |
| `created_at` | datetime | 入库时间 |

**检索接口**：

```python
# Python API
def search_similar(query: Union[str, Path, np.ndarray], top_k: int = 20, source: str = None) -> List[Asset]:
    """
    query: 文本描述 / 图片路径 / CLIP embedding
    返回: 最相似的 top_k 个素材
    """
```

### 3.3 技术策略

- **CLIP 模型选择**：`ViT-B-32` (open-clip-torch)，中文场景使用 `chinese-clip-vit-base-patch16`
- **向量存储**：SQLite + 手动实现的余弦相似度搜索（素材量<10万时足够）。超过10万素材后可迁移到 FAISS / ChromaDB
- **本地素材扫描**：`watchdog` 库监控素材目录变化，自动增量索引；首次运行全量扫描
- **自动打标**：CLIP zero-shot 分类 + 帧级别的物体检测（可选 YOLOv8 nano）

### 3.4 关键库

```
open-clip-torch>=2.24.0
torch>=2.1.0
Pillow>=10.0
watchdog>=4.0
faiss-cpu>=1.7  # (可选) 大规模向量检索
```

---

## 4. 模块3：爆款视频AI拆解引擎

### 4.1 功能边界

- **输入**：一条视频文件（本地路径或URL）
- **输出**：结构化JSON拆解报告 + 可视化HTML报告（含雷达图）
- **拆解维度**：画面 | 文案 | 音频 | 剪辑节奏

### 4.2 拆解维度详解与输出格式

#### 4.2.1 JSON报告结构

```json
{
  "meta": {
    "video_path": "path/to/video.mp4",
    "duration_sec": 58.3,
    "resolution": "1080x1920",
    "fps": 30,
    "analysis_time": "2026-05-20T15:30:00"
  },
  "scenes": [
    {
      "scene_id": 1,
      "start_sec": 0.0,
      "end_sec": 3.2,
      "duration_sec": 3.2,
      "shot_type": "close-up",
      "camera_motion": "static",
      "dominant_colors": ["#1a1a2e", "#e94560"],
      "brightness": 0.65,
      "saturation": 0.8,
      "subject": "product_hand_holding",
      "composition": "center",
      "text_overlays": ["限时优惠"],
      "transition_in": "cut",
      "transition_out": "dissolve"
    }
  ],
  "audio": {
    "has_bgm": true,
    "bgm_genre": "electronic_upbeat",
    "bgm_bpm": 128,
    "bgm_key": "C_minor",
    "voice_gender": "female",
    "voice_speed_chars_per_sec": 5.2,
    "voice_pitch_mean_hz": 220,
    "sfx_events": [
      {"time_sec": 2.1, "type": "whoosh", "duration": 0.5},
      {"time_sec": 15.0, "type": "ding", "duration": 0.3}
    ]
  },
  "script": {
    "full_text": "你知道吗？这个产品...",
    "segments": [
      {
        "index": 1,
        "start_sec": 0.0,
        "end_sec": 5.0,
        "text": "你知道吗？这个产品能解决你的大问题",
        "type": "hook",
        "keywords": ["产品", "解决", "问题"],
        "sentence_pattern": "rhetorical_question"
      }
    ],
    "structure": {
      "hook_pct": 0.10,
      "pain_point_pct": 0.25,
      "solution_pct": 0.40,
      "social_proof_pct": 0.15,
      "cta_pct": 0.10
    }
  },
  "editing": {
    "avg_shot_duration_sec": 2.1,
    "shot_count": 28,
    "tempo_curve": [2.1, 1.5, 3.0, 1.2, ...],
    "transitions": [
      {"type": "cut", "count": 20},
      {"type": "dissolve", "count": 5},
      {"type": "zoom_in", "count": 3}
    ],
    "text_appearances": [
      {"time_sec": 0.5, "text": "标题文字", "style": "bold_yellow", "duration_sec": 2.0}
    ]
  },
  "viral_factors": {
    "overall_score": 78,
    "dimensions": {
      "hook_strength": 85,
      "visual_quality": 72,
      "audio_appeal": 80,
      "pacing": 75,
      "information_density": 70
    }
  }
}
```

#### 4.2.2 分析方法清单

| 维度 | 方法 | 技术实现 |
|------|------|----------|
| 场景切割 | 自适应阈值检测 | PySceneDetect (`content` 或 `adaptive` 检测器) |
| 运镜类型 | 光流估计 | OpenCV `calcOpticalFlowFarneback`，分析全局运动向量 |
| 构图分析 | 三分法/中心检测 | 显著性检测 + 主体位置估计 |
| 色彩风格 | 调色LUT估计 | 提取关键帧的直方图特征 + 色彩聚类 |
| 文案转写 | 语音识别 | faster-whisper `medium` 模型（中文优化） |
| 文案结构 | NLP分段 | 基于时间戳 + BERT分类器判断段落功能 |
| BGM分离 | 音源分离 | demucs (4-stem: vocals/drums/bass/other) |
| BPM检测 | 时域/频域分析 | librosa `beat.tempo` |
| 音效检测 | 频谱峰值检测 | librosa onset + 短时能量异常检测 |
| 剪辑节奏 | 镜头切换频率 | 场景边界帧的帧间差异统计 |
| 转场类型 | 帧间差异模式分类 | 基于渐变检测 vs 硬切检测 |

### 4.3 关键库

```
opencv-python-headless>=4.9.0
pyscenedetect>=0.6.3
faster-whisper>=0.10.0
librosa>=0.10.1
demucs>=4.0.0  # Meta音源分离
soundfile>=0.12.0
```

### 4.4 命令行接口

```bash
# 分析一条视频，输出JSON报告 + HTML可视化
python -m src.analyzer.run --input video.mp4 --output outputs/reports/
```

---

## 5. 模块4：智能洗稿与重构

### 5.1 功能边界

- **输入**：模块3的拆解JSON报告 + 模块2的素材检索结果
- **输出**：新视频的结构化分镜表（JSON + 可视化HTML）
- **核心逻辑**：保留爆款结构，替换全部内容元素

### 5.2 洗稿原则

1. **结构借鉴，内容原创**：保留"钩子→痛点→解决方案→社会证明→CTA"的结构，全部文字用LLM重写
2. **素材替换策略**：
   - 画面素材：使用CLIP从素材库中找到构图/色调最相似的替代
   - BGM：匹配BPM和风格相近的曲目
   - 音效：同类型替换（转场音→转场音）
3. **差异化元素**：通过LLM注入新的案例、数据、角度，确保与原视频有本质区别

### 5.3 分镜表输出格式

```json
{
  "title": "新视频标题",
  "duration_total_sec": 55.0,
  "storyboard": [
    {
      "shot_id": 1,
      "start_sec": 0.0,
      "duration_sec": 5.0,
      "scene_description": "主持人面对镜头，背景为科技感办公室",
      "script_text": "你知道吗？90%的人都在浪费他们的生产力",
      "subtitle_text": "你知道吗？90%的人都在...",
      "asset_path": "assets/local/host_talking_01.mp4",
      "asset_fallback": "assets/clips/similar_opening.mp4",
      "transition": "cut",
      "effects": ["text_overlay:bold:yellow"],
      "audio": {
        "bgm": "assets/bgm/electronic_128bpm.wav",
        "bgm_volume": 0.3,
        "sfx": "assets/sfx/whoosh_01.wav"
      },
      "filter": "warm_lut_01"
    }
  ]
}
```

### 5.4 LLM集成方案

- **本地优先**：Ollama + Qwen2.5-7B / DeepSeek-R1-8B（中文写作能力强）
- **云端备选**：兼容 OpenAI API 格式 → 阿里云通义千问 / 百度文心一言 / DeepSeek API
- **Prompt策略**：结构化提示词模板，包含角色设定、拆解报告上下文、改写约束

```python
# LLM调用示例（langchain统一接口）
from langchain.prompts import ChatPromptTemplate
rewrite_prompt = ChatPromptTemplate.from_messages([
    ("system", "你是短视频文案专家，擅长{niche}领域的内容创作..."),
    ("human", "请基于以下爆款拆解报告，重写一个新的视频脚本...\n\n{analysis_json}")
])
```

### 5.5 关键库

```
langchain>=0.1.0
openai>=1.0.0  # 兼容多平台
ollama>=0.1.0  # 本地模型(可选)
```

---

## 6. 模块5：自动化剪辑与合成

### 6.1 两条技术路线

| | MoviePy 路线 (主力) | 剪映草稿路线 (实验) |
|---|---|---|
| 可控性 | 完全代码控制 | 受限于JSON协议 |
| 特效丰富度 | 基础（转场/文字/滤镜） | 丰富（剪映内置全部特效） |
| 跨平台 | Windows/Mac/Linux | 仅 Windows/Mac |
| 稳定性 | 高，无GUI依赖 | 版本更新可能破坏JSON兼容性 |
| 开发优先级 | Phase 1 立即实现 | Phase 2 调研后实现 |

### 6.2 MoviePy 合成流水线

```
输入: 分镜表JSON
  │
  ├─ 1. 素材加载 ─── 从分镜表中读取素材路径，裁剪到指定时间段
  ├─ 2. 转场衔接 ─── 在镜头间插入crossfade/slide/zoom转场
  ├─ 3. 字幕层叠 ─── 逐帧叠加SRT字幕（支持样式：描边/阴影/颜色）
  ├─ 4. 音频混音 ─── BGM循环 + 人声轨道 + 音效时间轴对齐
  ├─ 5. 调色应用 ─── 应用LUT或基础色彩调整（对比度/饱和度/色温）
  ├─ 6. 文字特效 ─── 叠加标题/贴纸文字（MoviePy TextClip + 动画）
  └─ 7. 导出渲染 ─── H.264编码，自适应分辨率/码率
```

### 6.3 剪映草稿方案（实验性）

- 剪映桌面版的草稿存储在 `%USERPROFILE%\AppData\Local\JianyingPro\User Data\Projects\com.lveditor.lv\`
- 草稿核心文件 `draft_content.json`，包含时间线、素材引用、特效配置
- **策略**：先手动在剪映中创建模板草稿，再用 Python 修改 JSON 中的素材引用路径和文字内容
- **风险**：JSON 格式无官方文档，版本更新可能不兼容。依赖社区逆向成果

### 6.4 关键库

```
moviepy>=2.0.0
Pillow>=10.0
numpy>=1.26
```

*注：MoviePy 2.0 内置 FFmpeg 调用，但仍需系统安装 FFmpeg。*

### 6.5 命令行接口

```bash
# 根据分镜表生成视频
python -m src.editor.pipeline --storyboard outputs/storyboards/new_video.json --output outputs/videos/
```

---

## 7. 模块6：发布与投流监控

### 7.1 发布API对接

| 平台 | API | 能力 | 限制 |
|------|-----|------|------|
| 抖音 | 抖音开放平台 Open API | 视频上传、话题设置、定时发布 | 需企业认证或个人开发者资质 |
| 小红书 | 小红书开放平台 | 笔记发布、图片/视频上传 | 接口较新，部分功能受限 |

### 7.2 分阶段实现策略

**Phase 1（模拟数据跑通）**：
- 发布接口用 Mock 实现，返回模拟成功响应
- 数据监测从本地 SQLite 读取模拟数据
- 重点验证数据流和UI展示正确性

**Phase 2（对接真实API）**：
- 抖音开放平台需：`client_key` + `client_secret` + 用户授权 `access_token`
- 小红书需：开发者资质审核
- 增加 Token 刷新、QPS限制、错误重试机制

### 7.3 数据监测

```
定时拉取 → SQLite存储 → 可视化仪表盘
  │
  ├─ 基础指标：播放量、点赞、评论、分享、收藏
  ├─ 深度指标：完播率、互动率、粉丝转化率
  ├─ 趋势指标：发布后24h/48h/7d各指标变化曲线
  └─ 对比分析：与历史视频同维度对比
```

### 7.4 投流建议引擎

- 基于规则 + 轻量ML模型的混合方案
- 规则层面：互动率 > 5% 且完播率 > 30% 的视频建议加投
- 模型层面：基于历史投放数据训练的 ROI 预测模型（可选XGBoost）
- 广告API：抖音 Marketing API（创建广告计划、设置预算、出价调整）

### 7.5 关键库

```
requests>=2.31
apscheduler>=3.10  # 定时任务
```

---

## 8. 数据流与存储设计

### 8.1 SQLite 表结构总览

```
┌───────────────────┐     ┌───────────────────┐     ┌───────────────────┐
│  discoveries      │     │  assets            │     │  analyses          │
│  (爬虫采集结果)    │────→│  (素材索引)         │←────│  (拆解报告存储)     │
└───────────────────┘     └───────────────────┘     └───────────────────┘
         │                        │                          │
         │                        ↓                          │
         │               ┌───────────────────┐               │
         └──────────────→│  storyboards       │←──────────────┘
                         │  (分镜表)           │
                         └─────────┬─────────┘
                                   │
                          ┌────────┴─────────┐
                          │  videos            │
                          │  (生成视频记录)     │
                          └────────┬─────────┘
                                   │
         ┌─────────────────────────┼─────────────────────────┐
         │                         │                          │
  ┌──────┴──────┐         ┌───────┴──────┐          ┌───────┴──────┐
  │  publish_logs│         │  performance  │          │  ad_campaigns │
  │  (发布记录)   │         │  (表现数据)    │          │  (广告投放)    │
  └─────────────┘         └──────────────┘          └──────────────┘
```

### 8.2 文件存储约定

- **原始下载**：`data/downloads/<platform>/<video_id>.mp4`
- **分析报告**：`outputs/reports/<video_id>_report.json` + `.html`
- **分镜表**：`outputs/storyboards/<project_name>_storyboard.json`
- **生成视频**：`outputs/videos/<project_name>_final.mp4`
- **日志文件**：`data/logs/<module>_<date>.log`（按天轮转）

---

## 9. 关键风险与替代方案

### 9.1 爬虫反爬风险 ⚠️⚠️⚠️

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| 抖音Web版API变更 | 高 | 爬虫失效 | 模块化设计，API层分离，快速适配 |
| IP被封 | 中 | 短期无法采集 | 代理池轮换，降低QPS，分时段采集 |
| 验证码升级 | 中 | 自动化中断 | ddddocr识别 + 人工打码降级方案 |
| 法律合规风险 | 低 | 账号/法律问题 | 仅采集公开数据，遵守robots.txt，用户自行配置Cookie |

**替代方案**：直接使用第三方数据服务API（如新榜、飞瓜），虽然付费但稳定合法。

### 9.2 剪映自动化风险 ⚠️⚠️

- **核心风险**：剪映草稿JSON无官方文档，版本升级可能导致字段变化，逆向工程不可持续
- **缓解**：MoviePy作为生产方案优先完善；剪映方案仅作为可选增强
- **UI自动化(win32gui/PyAutoGUI)备选**：最稳定的剪映集成方式，但速度慢、需独占桌面、不可后台运行

### 9.3 LLM调用成本与稳定性

- **风险**：云端API延迟/费用，本地模型质量不足
- **方案**：采用"本地Ollama优先(免费)→云端API降级(付费)"的fallback链
- **推荐云端API**：DeepSeek API（中文优秀、价格低）或阿里通义千问

### 9.4 视频处理性能

- **风险**：视频编码/解码耗时长，Whisper在CPU上慢
- **缓解**：
  - faster-whisper 已使用 CTranslate2 加速，CPU上medium模型约实时速度的1/3
  - MoviePy渲染可用 `threads` 参数并行编码
  - 建议最低硬件：16GB RAM + NVIDIA 8GB VRAM GPU（非必须但强烈建议）

---

## 10. 开发阶段规划

### Phase 1：基础设施 (预计 2-3 天)
- [ ] 项目初始化：目录结构、config.yaml、requirements.txt
- [ ] SQLite 数据库模型定义
- [ ] 配置加载模块
- [ ] 日志模块

### Phase 2：爬虫+素材库 (预计 5-7 天)
- [ ] 模块1：小红书爬虫（难度较低，先入手）
- [ ] 模块1：抖音爬虫
- [ ] 模块1：yt-dlp 视频下载器
- [ ] 模块2：CLIP 素材索引
- [ ] 模块2：本地素材扫描与相似搜索

### Phase 3：AI拆解引擎 (预计 5-7 天)
- [ ] 模块3：场景切割 + 视觉分析
- [ ] 模块3：音频分析 + Whisper转写
- [ ] 模块3：剪辑节奏分析
- [ ] 模块3：JSON报告 + HTML可视化 + 雷达图

### Phase 4：洗稿+分镜 (预计 3-4 天)
- [ ] 模块4：LLM客户端（Ollama + API fallback）
- [ ] 模块4：文案改写pipeline
- [ ] 模块4：分镜表生成 + 可视化

### Phase 5：视频合成 (预计 4-5 天)
- [ ] 模块5：MoviePy 合成引擎核心
- [ ] 模块5：转场、字幕、音频混音、滤镜模块
- [ ] 模块5：端到端管线（分镜表→视频）
- [ ] 模块5：剪映草稿协议调研

### Phase 6：发布+监控 (预计 3-4 天)
- [ ] 模块6：模拟发布管线
- [ ] 模块6：数据监测 + 可视化
- [ ] 模块6：投流建议引擎
- [ ] 模块6：真实API对接（抖音/小红书）

### Phase 7：Web UI + 集成 (预计 4-5 天)
- [ ] Streamlit 主页 + 各功能页面
- [ ] 端到端流水线串联
- [ ] 集成测试
- [ ] 用户文档

---

## 11. 附录：依赖清单

### requirements.in（顶层依赖，可锁定版本）

```
# --- 爬虫 ---
playwright>=1.40.0
playwright-stealth>=1.0.6
httpx>=0.27.0
yt-dlp>=2024.1
beautifulsoup4>=4.12
ddddocr>=1.0.5

# --- 视频处理 ---
opencv-python-headless>=4.9.0
pyscenedetect>=0.6.3
moviepy>=2.0.0
Pillow>=10.0

# --- 音频处理 ---
librosa>=0.10.1
soundfile>=0.12.0
demucs>=4.0.0

# --- AI/ML ---
faster-whisper>=0.10.0
open-clip-torch>=2.24.0
torch>=2.1.0

# --- LLM ---
langchain>=0.1.0
openai>=1.0.0
ollama>=0.1.0

# --- 数据 ---
pandas>=2.1.0
numpy>=1.26

# --- Web UI ---
streamlit>=1.28.0

# --- 工具 ---
omegaconf>=2.3.0
loguru>=0.7.0
tqdm>=4.66
apscheduler>=3.10
watchdog>=4.0
```

### 系统依赖

| 软件 | 版本 | 用途 | 安装方式 |
|------|------|------|----------|
| FFmpeg | 6.0+ | 视频编解码 | `winget install ffmpeg` 或官网下载 |
| Chromium | — | 浏览器自动化 | `playwright install chromium` |
| CUDA Toolkit | 12.1+ | GPU加速（可选） | NVIDIA官网 |
| Ollama | 0.1+ | 本地LLM（可选） | `ollama.ai` 下载安装 |

---

> **下一步**：请审阅以上方案，确认后我将开始 Phase 1 的项目初始化工作（目录结构、配置文件、数据库模型、依赖管理）。
