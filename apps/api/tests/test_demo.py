import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.conftest import auth_headers, register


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


def test_new_demo_purges_demos_older_than_a_day_and_never_real_businesses(client, database, monkeypatch, tmp_path):
    _enable(monkeypatch)
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))

    # Un negocio real, también viejo: nunca se toca.
    owner = register(client, "duena@example.com")
    real = client.post(
        "/api/v1/businesses",
        json={"name": "Tacos El Farol", "slug": "farol", "timezone": "America/Mexico_City"},
        headers=auth_headers(owner),
    )
    assert real.status_code == 201, real.text
    client.cookies.clear()

    # Una demo vieja con pedido pagado y una foto en disco.
    client.post("/api/v1/auth/demo")
    old = client.get("/api/v1/me").json()["memberships"][0]
    menu = client.get(f"/api/v1/public/menus/{old['slug']}").json()
    product = menu["categories"][0]["products"][0]
    order = client.post(
        f"/api/v1/public/menus/{old['slug']}/orders",
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},
        headers={"Idempotency-Key": "demo-vieja"},
    )
    assert order.status_code == 201, order.text
    paid = client.post(
        f"/api/v1/public/orders/{order.json()['token']}/payment-attempts", json={"phone_number": "5512346789"}
    )
    assert paid.status_code == 201, paid.text
    photos = tmp_path / old["business_id"]
    photos.mkdir()
    (photos / "foto.webp").write_bytes(b"x")
    client.cookies.clear()

    # Una demo reciente: se queda.
    client.post("/api/v1/auth/demo")
    recent = client.get("/api/v1/me").json()["memberships"][0]
    client.cookies.clear()

    engine = create_engine(database)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE businesses SET created_at = now() - interval '25 hours' WHERE id IN (:old, :real)"),
            {"old": old["business_id"], "real": real.json()["id"]},
        )

    assert client.post("/api/v1/auth/demo").status_code == 201

    with engine.connect() as conn:
        ids = {str(row[0]) for row in conn.execute(text("SELECT id FROM businesses"))}
        orders = conn.execute(text("SELECT count(*) FROM orders")).scalar_one()
        attempts = conn.execute(text("SELECT count(*) FROM payment_attempts")).scalar_one()
        emails = [row[0] for row in conn.execute(text("SELECT email FROM users"))]
    assert old["business_id"] not in ids
    assert recent["business_id"] in ids
    assert real.json()["id"] in ids
    assert len(ids) == 3
    assert orders == 0 and attempts == 0
    assert "duena@example.com" in emails
    assert len(emails) == 3
    assert not photos.exists()


def test_purge_refuses_a_window_shorter_than_an_hour(database):
    engine = create_engine(database)
    with pytest.raises(DBAPIError):
        with engine.begin() as conn:
            conn.execute(text("SELECT purge_demo_businesses(interval '5 minutes')"))
