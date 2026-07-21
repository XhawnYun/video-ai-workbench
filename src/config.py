"""
配置加载器 — 基于 OmegaConf + YAML

在模块首次 import 时自动加载 config.yaml 并注入环境变量，
确保所有 AI 模型缓存、临时文件、素材路径都写入 D 盘。

用法：
    from src.config import config         # 推荐 — 模块级单例
    from src.config import get_config     # 兼容旧代码
    from src.config import load_config    # 强制重新加载
"""

import os
from pathlib import Path
from omegaconf import OmegaConf, DictConfig

# ═══════════════════════════════════════════════════════════════
# 模块级变量
# ═══════════════════════════════════════════════════════════════

_config: DictConfig | None = None
_config_path: Path | None = None


# ═══════════════════════════════════════════════════════════════
# 轻量 .env 加载器（不依赖 python-dotenv）
# ═══════════════════════════════════════════════════════════════

def _load_dotenv_file() -> None:
    """读取项目根目录 .env 文件并注入 os.environ。

    规则：
      - 跳过空行和 # 注释行
      - 支持 KEY=VALUE 格式（等号两边可有空格）
      - 如果 os.environ 已有同名变量，不覆盖
      - 不引入任何外部依赖
    """
    dotenv_path = Path(__file__).parent.parent / ".env"
    if not dotenv_path.exists():
        return

    loaded_count = 0
    with open(dotenv_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            # 跳过空行和注释
            if not line or line.startswith("#"):
                continue
            # 解析 KEY=VALUE
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            # 去掉引号包裹
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value
                loaded_count += 1

    if loaded_count > 0:
        from loguru import logger
        logger.info(f".env 已加载: {loaded_count} 个变量 ({dotenv_path})")


# ═══════════════════════════════════════════════════════════════
# 公开 API
# ═══════════════════════════════════════════════════════════════

def load_config(config_path: str | Path | None = None) -> DictConfig:
    """加载 config.yaml 并立即注入环境变量。

    幂等：同一进程内多次调用不会重复加载（除非显式传 config_path）。
    调用时机：模块 import 时自动执行，无需手动调用。
    """
    global _config, _config_path

    if _config is not None and config_path is None:
        return _config

    if config_path is None:
        config_path = Path(__file__).parent.parent / "config.yaml"
    else:
        config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    _config_path = Path(config_path)
    _config = OmegaConf.load(config_path)

    _load_dotenv_file()     # 优先加载 .env 到 os.environ
    _resolve_paths()
    _inject_env_vars()
    _ensure_dirs()
    return _config


def get_config() -> DictConfig:
    """获取已加载的配置单例。若尚未加载则自动加载。"""
    global _config
    if _config is None:
        load_config()
    return _config


def reload_config(config_path: str | Path | None = None) -> DictConfig:
    """强制重新加载配置（会覆盖环境变量）。"""
    global _config
    _config = None
    return load_config(config_path)


# ═══════════════════════════════════════════════════════════════
# 内部函数
# ═══════════════════════════════════════════════════════════════

def _resolve_paths() -> None:
    """将配置中的相对路径解析为绝对路径。"""
    root = _config_path.parent

    for key in ("data_dir", "assets_dir", "outputs_dir", "logs_dir", "db_path", "tools_dir"):
        if key in _config.paths:
            p = Path(_config.paths[key])
            if not p.is_absolute():
                _config.paths[key] = str(root / p)

    # 模型缓存目录
    if "model_cache" in _config:
        for key in ("torch_home", "huggingface_home", "whisper_cache"):
            if key in _config.model_cache:
                p = Path(_config.model_cache[key])
                if not p.is_absolute():
                    _config.model_cache[key] = str(root / p)

    # 临时目录
    if "temp_dir" in _config:
        p = Path(_config.temp_dir)
        if not p.is_absolute():
            _config.temp_dir = str(root / p)

    # 素材目录
    if "assets" in _config:
        for key in ("local_dir", "clips_dir", "bgm_dir", "sfx_dir"):
            if key in _config.assets:
                p = Path(_config.assets[key])
                if not p.is_absolute():
                    _config.assets[key] = str(root / p)

    # FFmpeg 可执行文件路径
    if "ffmpeg" in _config and "executable" in _config.ffmpeg:
        p = Path(_config.ffmpeg.executable)
        if not p.is_absolute():
            _config.ffmpeg.executable = str(root / p)

    # 爬虫 / 下载输出目录
    for section in ("crawler", "downloads"):
        if section in _config and "output_dir" in _config[section]:
            p = Path(_config[section].output_dir)
            if not p.is_absolute():
                _config[section].output_dir = str(root / p)
        if section in _config and "ytdl_cache_dir" in _config[section]:
            p = Path(_config[section].ytdl_cache_dir)
            if not p.is_absolute():
                _config[section].ytdl_cache_dir = str(root / p)


def _inject_env_vars() -> None:
    """将 model_cache 和 temp_dir 配置注入环境变量，覆盖系统默认值。

    在 load_config() 中自动调用，确保任何后续 import 的库都使用 D 盘路径。
    生效范围：
      - TORCH_HOME              → PyTorch 模型缓存
      - HF_HOME                 → HuggingFace Hub 缓存
      - HUGGINGFACE_HUB_CACHE   → HuggingFace Hub 缓存（旧版兼容）
      - WHISPER_CACHE_DIR       → Whisper / faster-whisper 模型缓存
      - TMP / TEMP / TMPDIR     → Python tempfile 模块 + 外部工具
    """
    cfg = _config

    # ── 模型缓存 ──
    if "model_cache" in cfg:
        mc = cfg.model_cache
        if mc.get("torch_home"):
            os.environ["TORCH_HOME"] = mc.torch_home
        if mc.get("huggingface_home"):
            os.environ["HF_HOME"] = mc.huggingface_home
            os.environ["HUGGINGFACE_HUB_CACHE"] = mc.huggingface_home
        if mc.get("whisper_cache"):
            os.environ["WHISPER_CACHE_DIR"] = mc.whisper_cache

    # ── 临时目录 ──
    if "temp_dir" in cfg and cfg.temp_dir:
        os.environ["TMP"] = cfg.temp_dir
        os.environ["TEMP"] = cfg.temp_dir
        os.environ["TMPDIR"] = cfg.temp_dir
        # yt-dlp / ffmpeg / moviepy 等外部工具使用此变量
        os.environ["XDG_CACHE_HOME"] = cfg.temp_dir


def _ensure_dirs() -> None:
    """确保所有模型缓存和临时目录真实存在。"""
    cfg = _config
    dirs_to_create: list[str] = []

    if "model_cache" in cfg:
        mc = cfg.model_cache
        for key in ("torch_home", "huggingface_home", "whisper_cache"):
            val = mc.get(key, "")
            if val:
                dirs_to_create.append(val)

    if "temp_dir" in cfg and cfg.temp_dir:
        dirs_to_create.append(cfg.temp_dir)

    if "downloads" in cfg and cfg.downloads.get("ytdl_cache_dir"):
        dirs_to_create.append(cfg.downloads.ytdl_cache_dir)

    for d in dirs_to_create:
        os.makedirs(d, exist_ok=True)


# ═══════════════════════════════════════════════════════════════
# 模块 import 时自动执行（确保任何 from src.config import config
# 都能在第一时间触发环境变量注入）
# ═══════════════════════════════════════════════════════════════

config: DictConfig  # 模块级单例别名，兼容 import 习惯

try:
    _config = load_config()
    config = _config
except FileNotFoundError:
    # 允许在 config.yaml 不存在时仍能 import（如 CI 环境）
    # 调用 get_config() 时才会真正报错
    pass
