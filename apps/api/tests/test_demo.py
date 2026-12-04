from sqlalchemy import create_engine, text

from tests.conftest import auth_headers


def _enable(monkeypatch):
    monkeypatch.setenv("DEMO_ENABLED", "true")


def test_demo_login_is_off_by_default(client, monkeypatch):
    monkeypatch.delenv("DEMO_ENABLED", raising=False)
    assert client.get("/api/v1/auth/demo").json() == {"enabled": False}
    assert client.post("/api/v1/auth/demo").status_code == 404


def test_demo_login_gives_owner_session_with_sample_menu(client, monkeypatch):
    _enable(monkeypatch)
    assert client.get("/api/v1/auth/demo").json() == {"enabled": True}
    response = client.post("/api/v1/auth/demo")
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["csrf_token"]

    me = client.get("/api/v1/me").json()
    assert len(me["memberships"]) == 1
    membership = me["memberships"][0]
    assert membership["role"] == "owner"
    assert membership["slug"].startswith("demo-")

    menu = client.get(f"/api/v1/public/menus/{membership['slug']}").json()
    names = [product["name"] for category in menu["categories"] for product in category["products"]]
    assert len(names) >= 4
    assert all(
        isinstance(product["price_centavos"], int) and product["price_centavos"] > 0
        for category in menu["categories"]
        for product in category["products"]
    )
    assert len(menu["hours"]) == 7

    business_id = membership["business_id"]
    renamed = client.patch(
        f"/api/v1/businesses/{business_id}",
        json={"name": "Mi fonda"},
        headers=auth_headers(payload),
    )
    assert renamed.status_code == 200, renamed.text


def test_each_demo_is_isolated_and_has_no_usable_password(client, database, monkeypatch):
    _enable(monkeypatch)
    first = client.post("/api/v1/auth/demo").json()
    first_business = client.get("/api/v1/me").json()["memberships"][0]
    client.cookies.clear()
    second = client.post("/api/v1/auth/demo").json()
    second_business = client.get("/api/v1/me").json()["memberships"][0]

    assert first_business["business_id"] != second_business["business_id"]
    assert first_business["slug"] != second_business["slug"]

    foreign = client.get(f"/api/v1/businesses/{first_business['business_id']}")
    assert foreign.status_code in (403, 404)

    engine = create_engine(database)
    with engine.connect() as conn:
        emails = [row[0] for row in conn.execute(text("SELECT email FROM users"))]
    assert len(emails) == 2 and all(email.endswith("@demo.invalid") for email in emails)
    client.cookies.clear()
    for email in emails:
        attempt = client.post("/api/v1/auth/login", json={"email": email, "password": "clave-segura-1"})
        assert attempt.status_code == 401
    assert first["csrf_token"] != second["csrf_token"]


def test_demo_login_is_rate_limited(client, monkeypatch):
    _enable(monkeypatch)
    import app.routes.demo as demo

    monkeypatch.setattr(demo, "DEMO_LIMIT", 3)
    for _ in range(3):
        assert client.post("/api/v1/auth/demo").status_code == 201
    assert client.post("/api/v1/auth/demo").status_code == 429


def test_demo_login_is_refused_in_single_mode(client, monkeypatch):
    _enable(monkeypatch)
    monkeypatch.setenv("DEPLOYMENT_MODE", "single")
    assert client.post("/api/v1/auth/demo").status_code == 404
