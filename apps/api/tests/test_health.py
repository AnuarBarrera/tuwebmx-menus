from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_missing_database_url_returns_unavailable(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    # Reset cached engine between tests
    import app.db as db_module

    db_module._engine = None

    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "traceback" not in response.text.lower()
    assert "error" not in response.json()