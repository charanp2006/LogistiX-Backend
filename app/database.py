from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings


@lru_cache
def engine() -> Engine:
    if not settings.database_url:
        raise RuntimeError("Configure LOGISTIX_DATABASE_URL first")
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_timeout=3,
        connect_args={"timeout": 5}
        if "+pg8000" in settings.database_url.get_secret_value()
        else {"connect_timeout": 3},
    )


def reachable() -> bool:
    try:
        with engine().connect() as connection:
            return connection.scalar(text("SELECT 1")) == 1
    except (SQLAlchemyError, ValueError):
        return False
