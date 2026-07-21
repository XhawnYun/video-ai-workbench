# CURRENT_STATE_REPORT — Video AI Workbench V2 → V3 审计

**日期**: 2026-07-06
**范围**: `D:\video-ai-workbench` 全项目审计
**方法**: 逐文件阅读 + 运行时验证 + 模型-调用方交叉校验

---

## 1. 当前能运行的命令

| 命令 | 状态 | 说明 |
|------|------|------|
| `python run.py --help` | ✅ 正常 | argparse 构建阶段无任何 import，始终可用 |
| `python run.py init` | ✅ 正常 | 数据库创建成功 (SQLite @ `data/videos.db`) |
| `python run.py assets stats` | ✅ 正常 | 素材库查询成功 |
| `python run.py assets scan` | ✅ 可用 | 依赖 `opencv-python-headless` |
| `python run.py crawl` | ⚠️ 部分 | CSV导入可用；Playwright采集需要 `playwright` + 浏览器 |
| `python run.py analyze` | ⚠️ 依赖重 | 需要 `faster-whisper`, `demucs`, `open-clip-torch`, `torch` |
| `python run.py rewrite` | ❌ 导入崩溃 | `generate_storyboard_from_analysis` 不存在（见下） |
| `python run.py edit` | ❌ 参数崩溃 | `edit_from_storyboard()` 不接受 `engine` 参数（见下） |
| `python run.py publish` | ❌ 字段崩溃 | `PublishLog` 构造使用了不存在的列名（见下） |
| `python run.py monitor` | ❌ 字段崩溃 | `Performance` 使用了不存在的列名（见下） |
| `python run.py ad` | ❌ 字段崩溃 | `AdCampaign` 使用了不存在的列名（见下） |
| `python run.py web` | ⚠️ 需 streamlit | `pip install streamlit` 后可用 |

---

## 2. 当前缺失的模块

| 模块 | 状态 | 证据 |
|------|------|------|
| `src/rewriter/asset_query.py` | ✅ 存在 | 被 script_gen.py 导入 |
| `src/rewriter/structure_parser.py` | ✅ 存在 | V2 兼容层（内部调用 `explosive_list_to_viral_report`） |
| `src/rewriter/model_adapter.py` | ✅ 存在 | V1↔V2 桥接层 |
| `src/rewriter/data_models.py` | ✅ 存在 | V2 数据模型（12个dataclass） |
| `src/rewriter/text_rewrite.py` | ✅ 存在 | V2 TextRewriter 规则引擎 |
| `src/rewriter/llm_client.py` | ✅ 存在 | LLM 客户端 (Ollama→DeepSeek→OpenAI→Mock) |
| `src/editor/compose.py` | ✅ 存在 | MoviePy VideoComposer |
| `src/editor/transition.py` | ✅ 存在 | 转场效果库 |
| `src/editor/filter.py` | ✅ 存在 | 调色滤镜 |
| `src/editor/text_renderer.py` | ✅ 存在 | PIL 文字渲染 |
| `src/editor/jianying.py` | ✅ 存在 | 剪映草稿导出（实验） |
| `src/assets/scanner.py` | ✅ 存在 | 素材扫描器 |
| `src/assets/searcher.py` | ✅ 存在 | CLIP 相似搜索 |
| `src/assets/indexer.py` | ✅ 存在 | CLIP 索引器 |
| `src/assets/tagger.py` | ✅ 存在 | 标签器 |
| `src/publisher/xhs_api.py` | ✅ 存在 | Mock 实现 |
| `src/publisher/douyin_api.py` | ✅ 存在 | Mock 实现 |
| `src/publisher/monitor.py` | ✅ 存在 | 有字段不匹配问题 |
| `src/publisher/ad_api.py` | ✅ 存在 | 有字段不匹配问题 |
| `src/publisher/analytics.py` | ✅ 存在 | 有字段不匹配问题 |
| `src/ui/pages/*.py` | ✅ 存在 | 6 个页面模块 |

**结论**: 所有模块文件物理存在，无缺失的 `.py` 文件。

---

## 3. 当前是假实现或 Mock 的模块

| 模块 | Mock 程度 | 说明 |
|------|-----------|------|
| `src/publisher/xhs_api.py` | **100% Mock** | 笔记发布、状态查询、表现数据全部模拟。需真实小红书开放平台 API key 才能上线 |
| `src/publisher/douyin_api.py` | **100% Mock** | 视频上传、发布、表现数据全部模拟。需真实抖音开放平台 client_key 才能上线 |
| `src/publisher/ad_api.py` | **100% Mock** | DOU+/薯条投放全部模拟，且与 AdCampaign 模型字段不匹配 |
| `src/publisher/analytics.py` | **100% Mock** | 基于模拟数据做分析，Performance 模型字段不匹配 |
| `src/publisher/monitor.py` | **100% Mock** | Performance 模型字段不匹配 |
| `src/rewriter/llm_client.py` | **降级 Mock** | 当 Ollama/DeepSeek/OpenAI 全部不可用时，降级为 `MockOnlyClient`，返回硬编码文案 |
| `src/crawler/xiaohongshu.py` | **需真实 Cookie** | 无 Cookie 时可能无法获取数据；有 CSV 降级方案 |
| `src/crawler/douyin.py` | **尚未实现** | run.py 中标注 `[TODO] 抖音爬虫尚未实现` |
| `src/editor/jianying.py` | **实验性** | 剪映草稿导出而非直接合成 |

---

## 4. 数据结构不一致的位置

### 4.1 `run.py` vs `PublishLog` 模型 — **严重不匹配**

**run.py:200-211** 构造 PublishLog 使用了 4 个不存在的列：

```python
# run.py 使用的字段（错误）         # PublishLog 模型实际字段
log = PublishLog(
    video_id=None,                   # ✅ video_id (Integer, FK)
    platform=args.platform,          # ✅ platform (String(32))
    platform_post_id=post_id,        # ❌ 不存在！应该是 post_url
    title=args.title,                # ❌ 不存在！
    tags=args.tags.split(","),       # ❌ 不存在！
    status="published",              # ✅ status (String(32))
    published_at=datetime.now(),     # ❌ 不存在！应该是 publish_time
)
```

**PublishLog 模型实际列**: `id, video_id, platform, publish_time, status, post_url`

### 4.2 `monitor.py` vs `Performance` 模型 — **严重不匹配**

**monitor.py:_save_douyin_performance** 和 **_save_xhs_performance** 使用了大量不存在的列：

```python
# monitor.py 使用的字段（错误）      # Performance 模型实际字段
Performance(
    publish_log_id=log.id,           # ✅ publish_log_id (Integer, FK)
    platform="douyin",               # ❌ 不存在！
    platform_post_id=data.post_id,   # ❌ 不存在！
    play_count=...,                  # ✅ play_count
    like_count=...,                  # ✅ like_count
    comment_count=...,               # ✅ comment_count
    share_count=...,                 # ✅ share_count
    collect_count=...,               # ✅ collect_count
    completion_rate=...,             # ❌ 不存在！应该是 finish_rate
    interaction_rate=...,            # ✅ interaction_rate
    follower_gain=...,               # ❌ 不存在！
    recorded_at=...,                 # ❌ 不存在！应该是 stat_date
)
```

**Performance 模型实际列**: `id, publish_log_id, stat_date, play_count, like_count, comment_count, share_count, collect_count, finish_rate, interaction_rate`

### 4.3 `monitor.py` vs `PublishLog` 模型

**monitor.py:87** 访问 `publish_log.platform_post_id` — 不存在！PublishLog 模型没有此列。

### 4.4 `ad_api.py` vs `AdCampaign` 模型 — **严重不匹配**

```python
# ad_api.py 使用的字段（错误）       # AdCampaign 模型实际字段
AdCampaign(
    publish_log_id=...,              # ❌ 不存在！
    platform=...,                    # ✅ platform
    campaign_id=...,                 # ✅ campaign_id
    budget_daily=...,                # ❌ 不存在！应该是 budget
    bid_amount=...,                  # ❌ 不存在！
    spend=...,                       # ✅ spend
    impressions=...,                 # ❌ 不存在！
    clicks=...,                      # ❌ 不存在！
    roi=...,                         # ✅ roi
    status=...,                      # ✅ status
)
```

**AdCampaign 模型实际列**: `id, video_id, platform, campaign_id, budget, spend, roi, status`

### 4.5 `analytics.py` vs `Performance` 模型

**analytics.py:124** 使用 `Performance.platform` — Performance 模型无 `platform` 列。
**analytics.py** 多处使用 `Performance.platform_post_id` — 不存在。

### 4.6 `run.py` `cmd_edit` 参数不匹配

```python
# run.py:148-152
result = edit_from_storyboard(
    args.storyboard,
    output_dir=args.output or None,
    engine=args.engine,       # ❌ 'engine' is not a parameter of edit_from_storyboard()
)
```

`edit_from_storyboard()` 实际签名: `(storyboard_path, output_dir, dry_run, preview, use_assets, progress_callback)`

### 4.7 `run.py` `cmd_rewrite` 导入不存在的函数

```python
# run.py:124
from src.rewriter.script_gen import generate_storyboard_from_analysis
# ❌ 此函数不存在！实际函数名为 generate_storyboard 和 generate_storyboard_from_report_dict
```

### 4.8 `config.yaml` vs `config_v2.yaml` — 双重配置

项目根目录同时存在 `config.yaml` 和 `config_v2.yaml`，`src/config.py` 只加载 `config.yaml`。`config_v2.yaml` 的用途未定义，可能是废弃文件。

### 4.9 `src/rewriter_backup_phase2/` — 幽灵代码

存在 `src/rewriter_backup_phase2/` 目录，包含 10 个 `.py` 文件的旧版本备份。增加维护困惑。

---

## 5. 路径硬编码问题

### 5.1 `config.yaml` 中的所有路径都是硬编码绝对路径

```yaml
paths:
  root: D:/video-ai-workbench          # 硬编码 D 盘
  data_dir: D:/video-ai-workbench/data
  # ... 全部以 D:/video-ai-workbench/ 开头
```

**实际影响**: `src/config.py:_resolve_paths()` 只处理相对路径→绝对路径的转换。但由于 config.yaml 中全是绝对路径，`_resolve_paths()` 实际上没有做任何转换。如果项目移动到其他盘符（如 E:），需要手动修改 config.yaml。

### 5.2 字体路径硬编码

`src/editor/text_renderer.py:13-17`:
```python
font_paths = {
    "Microsoft YaHei": "C:/Windows/Fonts/msyh.ttc",
    "SimHei": "C:/Windows/Fonts/simhei.ttf",
    "Arial": "C:/Windows/Fonts/arial.ttf",
}
```

硬编码 `C:/Windows/Fonts/` — 在非 Windows 或非标准安装位置会失败。已有 fallback 到 `ImageFont.load_default()`，所以不影响启动。

### 5.3 `config.yaml` 直接暴露 ffmpeg 路径

```yaml
ffmpeg:
  executable: D:/video-ai-workbench/tools/ffmpeg.exe
```

如果 ffmpeg 不在该路径，MoviePy 会使用系统 PATH 中的 ffmpeg（有降级逻辑）。

---

## 6. API Key / Cookie / Token 泄露风险

### 🔴 严重：DeepSeek API Key 明文硬编码

**文件**: `config.yaml:126`
```yaml
deepseek:
  api_key: "sk-d720c5a823084d21915e355771fa3df9"
```

这是一个**真实的 DeepSeek API Key**，完全暴露在配置文件中。如果代码被提交到公开仓库（即使当前不是 git 仓库），该 key 将泄露。

**建议**: 
- 立即将该 key 移入环境变量（如 `DEEPSEEK_API_KEY`）
- 在 config.yaml 中使用 `${oc.env:DEEPSEEK_API_KEY}` (OmegaConf 变量插值)
- 将 `config.yaml` 加入 `.gitignore`（或使用 `config.example.yaml` 模式）

### 🟡 中等：Cookie 配置暴露

```yaml
crawler:
  xiaohongshu:
    cookie_str: ""
  douyin:
    cookie_str: ""
```

虽然当前为空字符串，但用户被引导将浏览器 Cookie 直接粘贴进 config.yaml。Cookie 中包含会话令牌，泄露后攻击者可冒充用户操作。

### 🟡 中等：OpenAI API Key 占位

```yaml
openai:
  api_key: ""
```

空字符串占位符 — 格式上引导用户直接填入 API key。应改为环境变量引用。

### 🟢 低：Mock 模式默认开启

```yaml
publisher:
  xiaohongshu:
    mock: true
  douyin:
    mock: true
```

发布模块默认使用 Mock。如果误将 `mock: false` 且未配置真实 API key，会静默失败或报错。风险较低但值得注意。

---

## 7. V3 最小闭环需要优先修复的文件清单

### ✅ Phase 0.1 已修复 (2026-07-06)

| 文件 | 修复内容 |
|------|----------|
| `run.py:124-133` | `cmd_rewrite`: `generate_storyboard_from_analysis` → `generate_storyboard_from_report_dict`；dict 访问 → 属性访问 |
| `run.py:147-153` | `cmd_edit`: 移除 `engine=` 参数（`edit_from_storyboard` 不接受此参数） |
| `run.py:199-213` | `cmd_publish`: PublishLog 字段修正 — `platform_post_id→post_url`, `published_at→publish_time` |

### ✅ Phase 0.2 已修复 (2026-07-06)

| 文件 | 修复内容 |
|------|----------|
| `run.py:88-118` | `cmd_analyze`: AnalysisReport dataclass → dict 兼容处理 (`hasattr(report, 'to_dict')`) |
| `run.py:144-168` | `cmd_edit`: 新增 `--dry-run` / `--preview` / `--use-assets` 参数并传递；`--engine jianying` 降级兼容提示 |
| `run.py:168` | `cmd_publish`: 移除不存在的 `GeneratedVideo` 导入 |
| `config.yaml:126` | DeepSeek API Key 清空，改为环境变量引导 |
| `src/rewriter/llm_client.py:19,238` | 新增 `import os`；优先读 `DEEPSEEK_API_KEY` 环境变量 |
| `.env.template` | **新建** — 环境变量模板文件 |
| `scripts/smoke_phase0.bat` | **新建** — Phase 0 冒烟测试脚本 (7步) |

### P0 — 仍待修复（V3.1 模型迁移）

| 优先级 | 文件 | 问题 | 状态 |
|--------|------|------|------|
| **V3.1** | `monitor.py:87` | `publish_log.platform_post_id` 不存在 | 待模型迁移 |
| **V3.1** | `monitor.py:99-144` | `Performance` 使用不存在的列 (`platform`, `platform_post_id`, `completion_rate`, `follower_gain`, `recorded_at`) | 待模型迁移 |
| **V3.1** | `ad_api.py:76-88` | `AdCampaign` 使用不存在的列 (`publish_log_id`, `budget_daily`, `bid_amount`, `impressions`, `clicks`) | 待模型迁移 |
| **V3.1** | `analytics.py:124-127` | `Performance.platform` 不存在 | 待模型迁移 |

---

## 8. 依赖检查

### 核心依赖（可安装）

| 包 | 版本 | 用途 | 状态 |
|----|------|------|------|
| omegaconf | 2.3.0 | 配置加载 | ✅ 已安装 |
| loguru | 0.7.3 | 日志 | ✅ 已安装 |
| sqlalchemy | 2.0.49 | 数据库 ORM | ✅ 已安装 |
| opencv-python-headless | 4.13.0.92 | 视频帧读取 | ✅ 已安装 |
| moviepy | 1.0.3 | 视频合成 | ✅ 已安装 |
| Pillow | 12.2.0 | 图像/字幕渲染 | ✅ 已安装 |
| numpy | 2.2.6 | 数值计算 | ✅ 已安装 |
| streamlit | 1.57.0 | Web UI | ✅ 已安装 |
| openai | 1.40.6 | LLM API 客户端 | ✅ 已安装 |
| pyyaml | 6.0.3 | YAML 解析 | ✅ 已安装 |
| tqdm | 4.67.3 | 进度条 | ✅ 已安装 |

### 可选依赖（未安装,懒加载）

| 包 | 用途 | 加载方式 |
|----|------|----------|
| playwright | 浏览器爬虫 | `run.py crawl` 时动态 import |
| faster-whisper | 语音识别 | `analyzer/script.py` 延迟 import |
| demucs | 音源分离 | `analyzer/audio.py` 延迟 import |
| open-clip-torch | CLIP 素材索引 | `assets/indexer.py` 延迟 import |
| torch | 深度学习框架 | 被 faster-whisper/open-clip 依赖 |
| librosa | 音频分析 | `assets/scanner.py` 延迟 import |
| scenedetect | 场景检测 | `analyzer/scene.py` (requirements.txt 中有 0.7) |

---

## 9. 总结

**Phase 0.1**: 修复 `run.py` 中 3 处崩溃 bug（rewrite 导入、edit 参数、publish 字段）。
**Phase 0.2**: 修复 `cmd_analyze` AnalysisReport 兼容、`cmd_edit` 补全参数、`config.yaml` API key 安全、`llm_client.py` 环境变量读取、新增 `.env.template` 和冒烟测试脚本。

**当前可稳定运行**: `--help` / `init` / `assets stats` / `edit --dry-run`（无需实际素材）。
**依赖测试数据**: `analyze` / `rewrite` / `edit --preview` 需要有效的 test_video.mp4 和上游输出文件。

**V3.1 待修复**: monitor / ad_api / analytics 的 ORM 字段不匹配（需要模型迁移，不在最小闭环范围内）。
