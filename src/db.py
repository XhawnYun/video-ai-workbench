"""
数据库初始化与 Session 管理 — SQLAlchemy 2.0 + SQLite。

All path resolution delegated to src.db_path.resolve_db_path().
"""
from __future__ import annotations

from sqlalchemy.orm import sessionmaker, Session
from loguru import logger

from .db_path import resolve_db_path
from .models import Base, create_engine_from_config

_engine = None
_SessionLocal = None
_current_db_path: str | None = None


def create_tables(db_path: str | None = None) -> None:
    """创建所有 ORM 表（幂等：已存在的表不会重复创建）。

    Args:
        db_path: 可选显式路径；None 时委托 resolve_db_path()。
    """
    global _engine, _SessionLocal, _current_db_path

    resolved = str(resolve_db_path(db_path))

    # ── 如果目标路径与当前 engine 不同 → 销毁旧连接 ──
    if _engine is not None and _current_db_path is not None:
        if resolved != _current_db_path:
            logger.info(
                f"DB path changed: {_current_db_path} → {resolved}"
                f" — disposing old engine"
            )
            _engine.dispose()
            _engine = None
            _SessionLocal = None

    if _engine is None:
        _engine = create_engine_from_config(resolved)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
        _current_db_path = resolved

    Base.metadata.create_all(_engine)
    logger.info(f"数据库表创建/确认完成: {resolved}")


def get_session() -> Session:
    """获取一个新的数据库会话。首次调用自动初始化。"""
    global _SessionLocal
    if _SessionLocal is None:
        create_tables()
    return _SessionLocal()


def close_db() -> None:
    """关闭数据库连接池。"""
    global _engine, _SessionLocal, _current_db_path
    if _engine:
        _engine.dispose()
        _engine = None
        _SessionLocal = None
        _current_db_path = None
        logger.debug("数据库连接已关闭")


# 向后兼容别名
init_db = create_tables
