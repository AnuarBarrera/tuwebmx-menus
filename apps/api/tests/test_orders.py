from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text

from tests.conftest import auth_headers, register

MEXICO = ZoneInfo("America/Mexico_City")


def _business(client, payload: dict, name: str = "Tacos El Farol", slug: str = "farol") -> dict:
    response = client.post(
        "/api/v1/businesses",
        json={"name": name, "slug": slug, "timezone": "America/Mexico_City"},
        headers=auth_headers(payload),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _hours(client, payload: dict, business_id: str, intervals: list[dict]) -> None:
    response = client.put(
        f"/api/v1/businesses/{business_id}/hours",
        json={"intervals": intervals},
        headers=auth_headers(payload),
    )
    assert response.status_code == 200, response.text


def _open_all_week(client, payload: dict, business_id: str) -> None:
    _hours(
        client,
        payload,
        business_id,
        [{"weekday": day, "opens": "00:00", "closes": "23:59"} for day in range(7)],
    )


def _product(
    client,
    payload: dict,
    business_id: str,
    *,
    name: str = "Pastor",
    price_centavos: int = 3500,
    disponible: bool = True,
    publicado: bool = True,
) -> str:
    category = client.post(
        f"/api/v1/businesses/{business_id}/categories",
        json={"name": "Tacos"},
        headers=auth_headers(payload),
    )
    assert category.status_code == 201, category.text
    product = client.post(
        f"/api/v1/businesses/{business_id}/products",
        json={
            "category_id": category.json()["id"],
            "name": name,
            "price_centavos": price_centavos,
            "disponible": disponible,
            "publicado": publicado,
        },
        headers=auth_headers(payload),
    )
    assert product.status_code == 201, product.text
    return product.json()["id"]


def _pay(client, token: str):
    return client.post(
        f"/api/v1/public/orders/{token}/payment-attempts",
        json={"phone_number": "5512346789"},
    )


def _order(client, slug: str, product_id: str, *, quantity: int = 1, key: str = "pedido-1", expected=None):
    body: dict = {"lines": [{"product_id": product_id, "quantity": quantity}], "service_ref": "Mesa 4"}
    if expected is not None:
        body["expected_total_centavos"] = expected
    return client.post(
        f"/api/v1/public/menus/{slug}/orders",
        json=body,
        headers={"Idempotency-Key": key},
    )


def test_idempotent_replay_returns_the_original_order(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"])

    first = _order(client, business["slug"], product_id, quantity=2, key="mismo-pedido")
    assert first.status_code == 201, first.text
    original = first.json()
    assert original["status"] == "awaiting_payment"
    assert original["total_centavos"] == 7000
    assert original["currency"] == "MXN"
    assert original["service_ref"] == "Mesa 4"
    assert original["payment"] is None
    assert "id" not in original
    assert original["lines"] == [
        {"name": "Pastor", "quantity": 2, "unit_price_centavos": 3500, "subtotal_centavos": 7000}
    ]

    replay = _order(client, business["slug"], product_id, quantity=2, key="mismo-pedido")
    assert replay.status_code == 200, replay.text
    assert replay.json()["token"] == original["token"]
    assert replay.json()["lines"] == original["lines"]

    mismatch = _order(client, business["slug"], product_id, quantity=1, key="mismo-pedido")
    assert mismatch.status_code == 409

    listed = client.get(f"/api/v1/businesses/{business['id']}/orders")
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] not in first.text
    assert listed.json()[0]["total_centavos"] == 7000
    assert listed.json()[0]["service_ref"] == "Mesa 4"
    assert listed.json()[0]["lines"] == [{"name": "Pastor", "quantity": 2}]


def test_replay_keeps_the_original_total_after_the_catalog_changes(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"], price_centavos=3500)
    first = _order(client, business["slug"], product_id, key="pedido-vivo", expected=3500)
    assert first.status_code == 201, first.text
    changed = client.patch(
        f"/api/v1/businesses/{business['id']}/products/{product_id}",
        json={"price_centavos": 4800, "publicado": False},
        headers=auth_headers(owner),
    )
    assert changed.status_code == 200, changed.text
    replay = _order(client, business["slug"], product_id, key="pedido-vivo", expected=3500)
    assert replay.status_code == 200, replay.text
    assert replay.json()["token"] == first.json()["token"]
    assert replay.json()["total_centavos"] == 3500


def test_price_mismatch_returns_409(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"], price_centavos=3500)
    changed = client.patch(
        f"/api/v1/businesses/{business['id']}/products/{product_id}",
        json={"price_centavos": 4800},
        headers=auth_headers(owner),
    )
    assert changed.status_code == 200, changed.text

    rejected = _order(client, business["slug"], product_id, expected=3500)
    assert rejected.status_code == 409
    assert "4800" in rejected.json()["detail"]
    assert client.get(f"/api/v1/businesses/{business['id']}/orders").json() == []


def test_unavailable_product_returns_409(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    sold_out = _product(client, owner, business["id"], name="Pastor", disponible=False)
    hidden = _product(client, owner, business["id"], name="Borrador", publicado=False)

    exhausted = _order(client, business["slug"], sold_out)
    assert exhausted.status_code == 409
    assert exhausted.json()["detail"] == "producto agotado"
    unpublished = _order(client, business["slug"], hidden, key="oculto")
    assert unpublished.status_code == 409
    assert unpublished.json()["detail"] == "producto no disponible"
    assert client.get(f"/api/v1/businesses/{business['id']}/orders").json() == []


def test_outside_hours_returns_409(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    today = datetime.now(MEXICO).weekday()
    _hours(
        client,
        owner,
        business["id"],
        [{"weekday": (today + 1) % 7, "opens": "00:00", "closes": "23:59"}],
    )
    product_id = _product(client, owner, business["id"])

    rejected = _order(client, business["slug"], product_id)
    assert rejected.status_code == 409
    assert rejected.json()["detail"] == "el negocio está cerrado"
    assert client.get(f"/api/v1/businesses/{business['id']}/orders").json() == []


def test_fake_confirm_marks_the_order_paid_and_reuses_a_pending_attempt(client, database):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"])
    operator = client.post(
        f"/api/v1/businesses/{business['id']}/operators",
        json={"email": "turno@example.com", "password": "clave-segura-2"},
        headers=auth_headers(owner),
    )
    assert operator.status_code == 201, operator.text
    assert operator.json()["role"] == "cocina"

    created = _order(client, business["slug"], product_id)
    assert created.status_code == 201, created.text
    token = created.json()["token"]
    order_id = client.get(f"/api/v1/businesses/{business['id']}/orders").json()[0]["id"]
    early = client.post(
        f"/api/v1/businesses/{business['id']}/orders/{order_id}/transition",
        json={"to_status": "preparing"},
        headers=auth_headers(owner),
    )
    assert early.status_code == 409

    first = _pay(client, token)
    assert first.status_code == 201, first.text
    attempt = first.json()
    assert attempt["provider"] == "fake"
    assert attempt["status"] == "pending"
    assert attempt["amount_centavos"] == 3500
    assert "qr_payload" not in attempt
    assert attempt["phone_number"] == "6789"
    assert attempt["simulation"] is True

    second = _pay(client, token)
    assert second.status_code == 200, second.text
    assert second.json()["id"] == attempt["id"]
    payments = client.get(f"/api/v1/businesses/{business['id']}/payments")
    assert payments.status_code == 200, payments.text
    assert len(payments.json()) == 1

    confirmed = client.post(f"/api/v1/public/orders/{token}/payment-attempts/{attempt['id']}/simulate")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    again = client.post(f"/api/v1/public/orders/{token}/payment-attempts/{attempt['id']}/simulate")
    assert again.status_code == 200, again.text
    visible = client.get(f"/api/v1/public/orders/{token}")
    assert visible.status_code == 200, visible.text
    assert visible.json()["status"] == "paid"
    assert visible.json()["payment"]["status"] == "confirmed"
    assert visible.json()["payment"]["simulation"] is True
    blocked = _pay(client, token)
    assert blocked.status_code == 409

    with create_engine(database).connect() as conn:
        events = conn.execute(text("SELECT count(*) FROM payment_events")).scalar_one()
    assert events == 1

    client.post("/api/v1/auth/logout", headers=auth_headers(owner))
    logged = client.post(
        "/api/v1/auth/login",
        json={"email": "turno@example.com", "password": "clave-segura-2"},
    )
    assert logged.status_code == 200, logged.text
    staff = logged.json()
    current = client.get(f"/api/v1/businesses/{business['id']}/orders").json()[0]["id"]
    for target in ("preparing", "ready", "completed"):
        moved = client.post(
            f"/api/v1/businesses/{business['id']}/orders/{current}/transition",
            json={"to_status": target},
            headers=auth_headers(staff),
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["status"] == target
    backward = client.post(
        f"/api/v1/businesses/{business['id']}/orders/{current}/transition",
        json={"to_status": "ready"},
        headers=auth_headers(staff),
    )
    assert backward.status_code == 409


def test_other_tenant_cannot_list_orders(client):
    owner_a = register(client, "a@example.com")
    business_a = _business(client, owner_a, slug="farol")
    _open_all_week(client, owner_a, business_a["id"])
    product_id = _product(client, owner_a, business_a["id"])
    created = _order(client, business_a["slug"], product_id)
    assert created.status_code == 201, created.text
    order_id = client.get(f"/api/v1/businesses/{business_a['id']}/orders").json()[0]["id"]

    owner_b = register(client, "b@example.com")
    orders = client.get(f"/api/v1/businesses/{business_a['id']}/orders")
    payments = client.get(f"/api/v1/businesses/{business_a['id']}/payments")
    daily = client.get(f"/api/v1/businesses/{business_a['id']}/reports/daily?date=2026-12-02")
    exported = client.get(f"/api/v1/businesses/{business_a['id']}/reports/payments.csv")
    moved = client.post(
        f"/api/v1/businesses/{business_a['id']}/orders/{order_id}/transition",
        json={"to_status": "cancelled"},
        headers=auth_headers(owner_b),
    )
    assert orders.status_code == 404
    assert payments.status_code == 404
    assert daily.status_code == 404
    assert exported.status_code == 404
    assert moved.status_code == 404


def test_daily_total_counts_only_confirmed_payments(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"], price_centavos=2500)
    today = datetime.now(MEXICO).date()

    def confirm(key: str) -> None:
        created = _order(client, business["slug"], product_id, key=key)
        assert created.status_code == 201, created.text
        token = created.json()["token"]
        attempt = _pay(client, token)
        assert attempt.status_code == 201, attempt.text
        paid = client.post(
            f"/api/v1/public/orders/{token}/payment-attempts/{attempt.json()['id']}/simulate"
        )
        assert paid.status_code == 200, paid.text

    confirm("cobro-1")
    confirm("cobro-2")
    pending = _order(client, business["slug"], product_id, key="cobro-3")
    assert pending.status_code == 201, pending.text
    waiting = _pay(client, pending.json()["token"])
    assert waiting.status_code == 201, waiting.text

    report = client.get(
        f"/api/v1/businesses/{business['id']}/reports/daily",
        params={"date": today.isoformat()},
    )
    assert report.status_code == 200, report.text
    assert report.json() == {
        "date": today.isoformat(),
        "timezone": "America/Mexico_City",
        "confirmed_centavos": 5000,
        "count": 2,
    }
    empty = client.get(
        f"/api/v1/businesses/{business['id']}/reports/daily",
        params={"date": (today - timedelta(days=1)).isoformat()},
    )
    assert empty.json()["confirmed_centavos"] == 0
    assert empty.json()["count"] == 0

    exported = client.get(f"/api/v1/businesses/{business['id']}/reports/payments.csv")
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    rows = exported.text.strip().splitlines()
    assert rows[0] == "id,order_id,status,amount_centavos,currency,provider"
    assert len(rows) == 4
    assert rows[1].endswith(",pending,2500,MXN,fake") or rows[2].endswith(",confirmed,2500,MXN,fake")
    assert sum(line.endswith(",confirmed,2500,MXN,fake") for line in rows[1:]) == 2
    assert sum(line.endswith(",pending,2500,MXN,fake") for line in rows[1:]) == 1


def test_cancel_is_rejected_after_a_pending_attempt(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"])

    first = _order(client, business["slug"], product_id, key="cancelable")
    assert first.status_code == 201, first.text
    first_id = client.get(f"/api/v1/businesses/{business['id']}/orders").json()[0]["id"]
    cancelled = client.post(
        f"/api/v1/businesses/{business['id']}/orders/{first_id}/transition",
        json={"to_status": "cancelled"},
        headers=auth_headers(owner),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"

    second = _order(client, business["slug"], product_id, key="con-cobro")
    assert second.status_code == 201, second.text
    token = second.json()["token"]
    attempt = _pay(client, token)
    assert attempt.status_code == 201, attempt.text
    second_id = client.get(f"/api/v1/businesses/{business['id']}/orders").json()[0]["id"]
    rejected = client.post(
        f"/api/v1/businesses/{business['id']}/orders/{second_id}/transition",
        json={"to_status": "cancelled"},
        headers=auth_headers(owner),
    )
    assert rejected.status_code == 409
    assert client.get(f"/api/v1/public/orders/{token}").json()["status"] == "awaiting_payment"
