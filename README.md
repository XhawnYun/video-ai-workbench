# 全平台短视频AI运营工作台

多平台热门内容发现 + AI 拆解 + 脚本重写 + 视频合成 + 一键发布。

---

## 开发环境约定

### 1. 路径 — 严禁硬编码

**所有文件路径必须通过 `config.yaml` 获取，严禁在代码中硬编码 `C:\Users\...` 或任何绝对用户路径。**

```python
# ✅ 正确
from src.config import config
output = config.paths.data_dir          # D:/video-ai-workbench/data
model_path = config.model_cache.torch_home  # D:/model_cache/torch

# ❌ 错误
output = "C:/Users/18337/Desktop/output"
cache = os.path.expanduser("~/.cache/huggingface")
```

### 2. 模型缓存 / 下载 / 临时文件

**所有模型加载、下载输出、临时文件必须使用 `config.model_cache` 和 `config.temp_dir` 中设定的路径。**

| 配置项 | 对应环境变量 | 用途 |
|--------|-------------|------|
| `model_cache.torch_home` | `TORCH_HOME` | PyTorch 预训练模型 |
| `model_cache.huggingface_home` | `HF_HOME` | HuggingFace Hub 模型 |
| `model_cache.whisper_cache` | `WHISPER_CACHE_DIR` | Whisper 模型 |
| `temp_dir` | `TEMP` / `TMP` / `TMPDIR` | moviepy 临时帧、tempfile |
| `downloads.output_dir` | — | 视频下载输出 |
| `downloads.ytdl_cache_dir` | `XDG_CACHE_HOME` | yt-dlp 缓存 |

### 3. pip 安装新依赖

安装任何新包时，**必须指定 D 盘缓存目录**：

```bash
# 方式一：临时设置环境变量
set PIP_CACHE_DIR=D:\pip_cache && pip install <package>

# 方式二：使用 --cache-dir 参数
pip install <package> --cache-dir D:\pip_cache
```

> `pip config set global.cache-dir D:\pip_cache` 已全局配置，新终端窗口可能需重新设置。

### 4. 每次运行前

在命令行中先执行项目根目录下的环境初始化脚本：

```cmd
D:\video-ai-workbench\activate_env.bat
```

该脚本会设置所有必需的环境变量并创建缓存目录。即使忘记执行，`src/config.py` 在 import 时也会自动注入这些变量，但建议主动执行以确保万无一失。

### 5. 目录结构（D 盘）

```
D:\
├── model_cache\
│   ├── torch\          # PyTorch 模型 (TORCH_HOME)
│   ├── huggingface\    # HuggingFace Hub 模型 (HF_HOME)
│   └── whisper\        # Whisper 模型 (WHISPER_CACHE_DIR)
├── pip_cache\          # pip 下载缓存 (PIP_CACHE_DIR)
└── temp\               # 临时文件 (TEMP/TMP/TMPDIR)
    └── torchinductor_18337\  # PyTorch Inductor 编译缓存

D:\video-ai-workbench\
├── activate_env.bat    # 环境初始化脚本
├── config.yaml         # 全局配置（所有路径的唯一来源）
├── src\
│   └── config.py       # 配置加载器（import 时自动注入环境变量）
├── assets\
│   ├── local\          # 本地素材
│   ├── clips\          # 视频片段
│   ├── bgm\            # 背景音乐
│   └── sfx\            # 音效
├── data\
│   ├── crawler\        # 爬虫结果 CSV
│   ├── downloads\      # 视频下载输出
│   ├── ytdl_cache\     # yt-dlp 缓存
│   └── logs\           # 日志
└── outputs\            # 合成视频输出
```

---

## 快速开始

```bash
# 1. 初始化环境
activate_env.bat

# 2. 安装依赖
pip install -r requirements.txt --cache-dir D:\pip_cache

# 3. 扫描本地素材
python -m src.assets.scanner

# 4. 生成 CLIP 嵌入
python -m src.assets.indexer --source local --device cpu

# 5. 搜索相似素材
python -m src.assets.searcher "夕阳风景" -k 10

# 6. 抖音热门采集（需先启动 Chrome 调试模式）
python -m src.crawler.douyin --keyword "AI工具" --max-results 30

# 7. 批量下载视频
python -m src.crawler.downloader --csv data/crawler/douyin_results.csv
```

---

## 依赖

```
python>=3.10
torch
open-clip-torch
Pillow
opencv-python-headless
numpy
sqlalchemy
omegaconf
loguru
yt-dlp
playwright
```
