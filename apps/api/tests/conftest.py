import os
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from alembic import command
from app.main import app


@pytest.fixture(scope="session")
def migrated_database():
    migration_url = os.environ.get("MIGRATION_DATABASE_URL")
    if not migration_url:
        pytest.skip("MIGRATION_DATABASE_URL is not set")
    os.environ.setdefault("APP_DB_PASSWORD", "change-me")
    os.environ.setdefault("JWT_SECRET", "test-secret-value")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    yield migration_url


@pytest.fixture
def database(migrated_database):
    engine = create_engine(migrated_database)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                TRUNCATE TABLE
                  payment_events, payment_attempts, order_lines, orders,
                  menu_import_files, menu_imports,
                  products, categories, business_hours, stored_files,
                  memberships, businesses, sessions, auth_attempts, users
                RESTART IDENTITY CASCADE
                """
            )
        )
    import app.db as db_module

    db_module._engine = None
    yield migrated_database


@pytest.fixture
def client(database):
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str, password: str = "clave-segura-1") -> dict:
    response = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def auth_headers(payload: dict) -> dict[str, str]:
    return {"X-CSRF-Token": payload["csrf_token"]}
