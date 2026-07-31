"""
Thin re-export — all path resolution lives in src.db_path.

Import this from agent code to avoid depending on src.db directly
for path resolution.  The actual logic is a single source of truth
in src.db_path.resolve_db_path().
"""
from src.db_path import resolve_db_path, get_env_key

# Backward-compatible alias for existing agent callers
resolve_agent_db_path = resolve_db_path
