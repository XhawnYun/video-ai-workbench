"""
数据库初始化与 Session 管理 — SQLAlchemy 2.0 + SQLite。
"""

from sqlalchemy.orm import sessionmaker, Session
from loguru import logger

from .config import get_config
from .models import Base, create_engine_from_config

_engine = None
_SessionLocal = None


def create_tables(db_path: str | None = None) -> None:
    """创建所有 ORM 表（幂等：已存在的表不会重复创建）。

    Args:
        db_path: SQLite 数据库路径，默认从 config.yaml 读取
    """
    global _engine, _SessionLocal

    if db_path is None:
        cfg = get_config()
        db_path = cfg.paths.db_path

    _engine = create_engine_from_config(db_path)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)

    Base.metadata.create_all(_engine)
    logger.info(f"数据库表创建/确认完成: {db_path}")


def get_session() -> Session:
    """获取一个新的数据库会话。首次调用自动初始化。"""
    global _SessionLocal
    if _SessionLocal is None:
        create_tables()
    return _SessionLocal()


def close_db() -> None:
    """关闭数据库连接池。"""
    global _engine, _SessionLocal
    if _engine:
        _engine.dispose()
        _engine = None
        _SessionLocal = None
        logger.debug("数据库连接已关闭")


# 向后兼容别名
init_db = create_tables
