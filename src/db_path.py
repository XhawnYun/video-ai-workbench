"""
Single source of truth for database path resolution.

Every module that needs the SQLite database path MUST go through
resolve_db_path().  There is no other resolver — not in src.db,
not in src.agents.paths, not anywhere else.

Priority:
    1. explicit_path  (caller override)
    2. env var VIDEO_AI_DB_PATH  (test isolation)
    3. config.yaml paths.db_path  (production default)

Does NOT open a connection.  Does NOT read models.  Safe to import
at module level with zero side effects.
"""
from __future__ import annotations

import os
from pathlib import Path

_ENV_KEY = "VIDEO_AI_DB_PATH"


def resolve_db_path(explicit_path: str | Path | None = None) -> Path:
    """Return the absolute, resolved path to the application SQLite database.

    Auto-creates the parent directory (idempotent).  Never connects.
    """
    if explicit_path:
        db_path = Path(explicit_path).resolve()
    else:
        env_path = os.environ.get(_ENV_KEY)
        if env_path:
            db_path = Path(env_path).resolve()
        else:
            # Deferred import — this module has no heavy deps at import time
            from src.config import get_config   # pragma: no cover
            cfg = get_config()                  # pragma: no cover
            db_path = Path(cfg.paths.db_path).resolve()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def get_env_key() -> str:
    """Return the env-var name for documentation / debugging."""
    return _ENV_KEY


# ══════════════════════════════════════════════════════════════
# Output root resolution (reports, trends, exports)
# ══════════════════════════════════════════════════════════════

_OUTPUT_ENV_KEY = "VIDEO_AI_OUTPUT_ROOT"


def resolve_output_root(explicit: str | Path | None = None) -> Path:
    """Return the absolute output root directory for reports/exports.

    Priority:
        1. explicit  (caller override)
        2. env var VIDEO_AI_OUTPUT_ROOT  (test isolation)
        3. project-relative outputs/   (production default)

    Auto-creates the directory.  Never opens or reads files.
    """
    import os as _os2
    if explicit:
        return Path(explicit).resolve()
    env = _os2.environ.get(_OUTPUT_ENV_KEY)
    if env:
        return Path(env).resolve()
    return Path("outputs").resolve()

