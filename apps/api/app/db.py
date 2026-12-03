import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

_engine: Engine | None = None


def get_database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


def get_engine() -> Engine | None:
    global _engine
    url = get_database_url()
    if not url:
        return None
    if _engine is None:
        _engine = create_engine(url, pool_pre_ping=True)
    return _engine


def set_context(conn, *, business_id: str | None, user_id: str | None, access: str) -> None:
    conn.execute(
        text(
            """
            SELECT
              set_config('app.business_id', :business_id, true),
              set_config('app.user_id', :user_id, true),
              set_config('app.access', :access, true)
            """
        ),
        {
            "business_id": business_id or "",
            "user_id": user_id or "",
            "access": access,
        },
    )


def check_database() -> bool:
    engine = get_engine()
    if engine is None:
        return False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False