import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.db import set_context


def test_runtime_role_cannot_bypass_rls(database):
    admin = create_engine(database)
    with admin.connect() as conn:
        role = conn.execute(
            text(
                """
                SELECT rolsuper, rolbypassrls
                FROM pg_roles
                WHERE rolname = 'menus_app'
                """
            )
        ).one()
        owner = conn.execute(
            text("SELECT tableowner FROM pg_tables WHERE tablename = 'products'")
        ).scalar_one()
    assert role.rolsuper is False
    assert role.rolbypassrls is False
    assert owner == "menus_migrator"


def test_missing_context_and_reused_connection_hide_rows(database):
    business_a = uuid4()
    business_b = uuid4()
    admin = create_engine(database)
    with admin.begin() as conn:
        for business_id, slug in ((business_a, "puesto-a"), (business_b, "puesto-b")):
            conn.execute(
                text(
                    """
                    INSERT INTO businesses (id, slug, name, timezone)
                    VALUES (:id, :slug, :slug, 'America/Mexico_City')
                    """
                ),
                {"id": str(business_id), "slug": slug},
            )
    runtime = create_engine(os.environ["DATABASE_URL"], pool_size=1, max_overflow=0)
    with runtime.connect() as conn:
        transaction = conn.begin()
        set_context(conn, business_id=str(business_a), user_id=None, access="member")
        visible = conn.execute(text("SELECT slug FROM businesses ORDER BY slug")).scalars().all()
        assert visible == ["puesto-a"]
        transaction.commit()
    with runtime.connect() as conn:
        visible = conn.execute(text("SELECT slug FROM businesses")).scalars().all()
        assert visible == []
        conn.rollback()
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    """
                    INSERT INTO businesses (id, slug, name, timezone)
                    VALUES (:id, 'intruso', 'Intruso', 'America/Mexico_City')
                    """
                ),
                {"id": str(uuid4())},
            )
