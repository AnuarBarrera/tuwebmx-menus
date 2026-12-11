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
                  memberships, businesses, sessions, auth_attempts, login_codes, users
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


@pytest.fixture(autouse=True)
def no_real_pey(monkeypatch):
    """Ninguna prueba llega a Pey: sin clave y sin red. Las pruebas de Pey inyectan su propio transporte."""
    monkeypatch.setenv("PEY_API_KEY", "")
    monkeypatch.setenv("PEY_WEBHOOK_SECRET", "")
    monkeypatch.setenv("DEMO_PEY_BANK_ACCOUNT_ID", "")
    import app.pey as pey_module

    def refuse(request):
        raise AssertionError(f"una prueba intentó llamar a Pey: {request.url}")

    import httpx

    monkeypatch.setattr(pey_module, "_transport", httpx.MockTransport(refuse))


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    """Ninguna prueba manda correo real. test_login_code instala su propio buzón."""
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("MAIL_FROM", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    import httpx

    import app.mailer as mailer_module

    def refuse(request):
        raise AssertionError(f"una prueba intentó mandar correo: {request.url}")

    monkeypatch.setattr(mailer_module, "_transport", httpx.MockTransport(refuse))

    def refuse_smtp(host, port, timeout):
        raise AssertionError(f"una prueba intentó mandar correo por SMTP: {host}:{port}")

    monkeypatch.setattr(mailer_module, "_smtp_factory", refuse_smtp)
