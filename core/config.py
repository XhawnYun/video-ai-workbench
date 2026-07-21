"""
Configuration loader — unified entry for all layers.

Loads config.yaml at module import time.
All other modules import get_config() from here — never from src.config.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml


# ═══════════════════════════════════════════════════════════════════════════
# Module-level singleton
# ═══════════════════════════════════════════════════════════════════════════

_config: dict[str, Any] | None = None
_config_path: Path | None = None


def _find_config() -> Path:
    """Locate config.yaml — search from project root upward."""
    candidates = [
        Path(__file__).parent.parent / "config.yaml",       # <project>/config.yaml
        Path.cwd() / "config.yaml",                          # cwd
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        "config.yaml not found. Create one at the project root."
    )


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load config.yaml, resolve paths, inject env vars.

    Idempotent — returns cached config on subsequent calls.

    Args:
        path: Override config path. None = auto-detect.

    Returns:
        Parsed config dictionary.
    """
    global _config, _config_path

    if _config is not None and path is None:
        return _config

    config_path = Path(path) if path else _find_config()

    with open(config_path, encoding="utf-8") as f:
        _config = yaml.safe_load(f)

    _config_path = config_path
    _resolve_paths(_config)
    _inject_env(_config)

    return _config


def get_config() -> dict[str, Any]:
    """Return the cached config singleton. Auto-loads if needed."""
    if _config is None:
        return load_config()
    return _config


def reload_config() -> dict[str, Any]:
    """Force reload config from disk."""
    global _config
    _config = None
    return load_config()


# ═══════════════════════════════════════════════════════════════════════════
# Internal helpers
# ═══════════════════════════════════════════════════════════════════════════

def _resolve_paths(cfg: dict[str, Any]) -> None:
    """Resolve relative paths in config to absolute."""
    project_root = Path(__file__).parent.parent
    path_keys = [
        ("paths", "outputs_dir"),
        ("paths", "assets_dir"),
        ("paths", "data_dir"),
        ("paths", "logs_dir"),
        ("paths", "models_dir"),
    ]
    for section, key in path_keys:
        section_dict = cfg.get(section, {})
        if key in section_dict:
            p = Path(section_dict[key])
            if not p.is_absolute():
                section_dict[key] = str(project_root / p)


def _inject_env(cfg: dict[str, Any]) -> None:
    """Override config values from environment variables.

    Supported env vars:
        LLM_API_KEY       → llm.api_key
        LLM_MODEL         → llm.model
        DEEPSEEK_API_KEY  → llm.deepseek.api_key
        OPENAI_API_KEY    → llm.openai.api_key
        DB_PATH           → database.path
    """
    env_map = {
        "LLM_API_KEY": ("llm", "api_key"),
        "LLM_MODEL": ("llm", "model"),
        "DEEPSEEK_API_KEY": ("llm", "deepseek", "api_key"),
        "OPENAI_API_KEY": ("llm", "openai", "api_key"),
        "DB_PATH": ("database", "path"),
    }
    for env_var, keys in env_map.items():
        val = os.environ.get(env_var)
        if val:
            d = cfg
            for k in keys[:-1]:
                d = d.setdefault(k, {})
            d[keys[-1]] = val
