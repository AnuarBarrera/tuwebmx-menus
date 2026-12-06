from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from sqlalchemy import create_engine, text

from tests.conftest import auth_headers, register
from tests.test_orders import _business, _open_all_week, _order, _pay, _product

MEXICO = ZoneInfo("America/Mexico_City")
PHONE = "5512346789"
CLABE = "012345678901234568"


def _staff(client, owner: dict, business_id: str, email: str, role: str) -> dict:
    created = client.post(
        f"/api/v1/businesses/{business_id}/staff",
        json={"email": email, "password": "clave-segura-2", "role": role},
        headers=auth_headers(owner),
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == role
    return created.json()


def _switch(client, current: dict, email: str, password: str = "clave-segura-2") -> dict:
    logged_out = client.post("/api/v1/auth/logout", headers=auth_headers(current))
    assert logged_out.status_code == 204, logged_out.text
    logged = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert logged.status_code == 200, logged.text
    return logged.json()


def _rows(content: bytes) -> list[tuple]:
    book = load_workbook(BytesIO(content))
    return [tuple(row) for row in book.active.iter_rows(values_only=True)]


def test_cash_excel_delivered_and_cocina_forbidden(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    business_id = business["id"]
    _open_all_week(client, owner, business_id)
    product_id = _product(client, owner, business_id, price_centavos=3500)
    _staff(client, owner, business_id, "cocina@example.com", "cocina")
    _staff(client, owner, business_id, "caja@example.com", "caja")

    digital = _order(client, business["slug"], product_id, key="digital")
    assert digital.status_code == 201, digital.text
    assert digital.json()["order_number"] == 1
    token = digital.json()["token"]
    attempt = _pay(client, token)
    assert attempt.status_code == 201, attempt.text
    paid = client.post(f"/api/v1/public/orders/{token}/payment-attempts/{attempt.json()['id']}/simulate")
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "confirmed"
    assert paid.json()["provider"] == "fake"
    assert "qr_payload" not in paid.json()

    cashable = _order(client, business["slug"], product_id, key="efectivo")
    assert cashable.status_code == 201, cashable.text
    assert cashable.json()["order_number"] == 2
    listed = client.get(f"/api/v1/businesses/{business_id}/orders").json()
    ids = {row["order_number"]: row["id"] for row in listed}

    cocina = _switch(client, owner, "cocina@example.com")
    assert client.post(
        f"/api/v1/businesses/{business_id}/orders/{ids[2]}/cash",
        headers=auth_headers(cocina),
    ).status_code == 403
    assert client.post(
        f"/api/v1/businesses/{business_id}/cash-sales",
        json={"concept": "Mostrador", "amount_centavos": 1500},
        headers=auth_headers(cocina),
    ).status_code == 403
    assert client.get(f"/api/v1/businesses/{business_id}/reports/sales.xlsx").status_code == 403
    assert client.patch(
        f"/api/v1/businesses/{business_id}/products/{product_id}",
        json={"price_centavos": 1},
        headers=auth_headers(cocina),
    ).status_code == 403
    available = client.patch(
        f"/api/v1/businesses/{business_id}/products/{product_id}",
        json={"disponible": False},
        headers=auth_headers(cocina),
    )
    assert available.status_code == 200, available.text
    assert available.json()["disponible"] is False
    assert available.json()["price_centavos"] == 3500

    for target in ("preparing", "ready", "completed"):
        moved = client.post(
            f"/api/v1/businesses/{business_id}/orders/{ids[1]}/transition",
            json={"to_status": target},
            headers=auth_headers(cocina),
        )
        assert moved.status_code == 200, moved.text
    hidden = client.get(f"/api/v1/public/orders/{token}")
    assert hidden.status_code == 404
    assert hidden.json() == {"detail": "pedido entregado"}
    assert PHONE not in hidden.text

    caja = _switch(client, cocina, "caja@example.com")
    assert client.patch(
        f"/api/v1/businesses/{business_id}/products/{product_id}",
        json={"price_centavos": 9},
        headers=auth_headers(caja),
    ).status_code == 403
    cashed = client.post(
        f"/api/v1/businesses/{business_id}/orders/{ids[2]}/cash",
        headers=auth_headers(caja),
    )
    assert cashed.status_code == 200, cashed.text
    assert cashed.json()["status"] == "paid"
    assert cashed.json()["order_number"] == 2
    sale = client.post(
        f"/api/v1/businesses/{business_id}/cash-sales",
        json={"concept": "Mostrador", "amount_centavos": 1500},
        headers=auth_headers(caja),
    )
    assert sale.status_code == 201, sale.text
    assert sale.json() == {
        "id": sale.json()["id"],
        "order_number": 3,
        "status": "paid",
        "total_centavos": 1500,
        "concept": "Mostrador",
    }
    exported = client.get(f"/api/v1/businesses/{business_id}/reports/sales.xlsx")
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    today = datetime.now(MEXICO).date().isoformat()
    assert _rows(exported.content) == [
        ("fecha", "numero_orden", "tipo", "estado", "total_centavos"),
        (today, 1, "digital", "completed", 3500),
        (today, 2, "efectivo", "paid", 3500),
        (today, 3, "efectivo", "paid", 1500),
    ]

    for target in ("preparing", "ready", "completed"):
        moved = client.post(
            f"/api/v1/businesses/{business_id}/orders/{ids[2]}/transition",
            json={"to_status": target},
            headers=auth_headers(caja),
        )
        assert moved.status_code == 200, moved.text
    hidden_cash = client.get(f"/api/v1/public/orders/{cashable.json()['token']}")
    assert hidden_cash.status_code == 404
    assert hidden_cash.json()["detail"] == "pedido entregado"
    assert "lines" not in hidden_cash.json()


def test_push_phone_is_stored_and_masked(client, database):
    owner = register(client, "duena@example.com")
    business = _business(client, owner, slug="faro")
    _open_all_week(client, owner, business["id"])
    product_id = _product(client, owner, business["id"])
    created = _order(client, business["slug"], product_id)
    assert created.status_code == 201, created.text
    token = created.json()["token"]

    rejected = client.post(
        f"/api/v1/public/orders/{token}/payment-attempts",
        json={"phone_number": "551234678"},
    )
    assert rejected.status_code == 400
    spaced = client.post(
        f"/api/v1/public/orders/{token}/payment-attempts",
        json={"phone_number": "5512346789 "},
    )
    assert spaced.status_code == 400

    attempt = _pay(client, token)
    assert attempt.status_code == 201, attempt.text
    body = attempt.json()
    assert body["provider"] == "fake"
    assert body["status"] == "pending"
    assert body["simulation"] is True
    assert body["phone_number"] == "6789"
    assert "qr_payload" not in body
    assert PHONE not in attempt.text

    visible = client.get(f"/api/v1/public/orders/{token}")
    assert visible.status_code == 200, visible.text
    assert visible.json()["lines"]
    assert visible.json()["payment"]["phone_number"] == "6789"
    assert PHONE not in visible.text

    with create_engine(database).connect() as conn:
        stored = conn.execute(text("SELECT phone_number FROM payment_attempts")).scalar_one()
    assert stored == PHONE


def test_owner_stores_clabe_and_staff_receives_403(client):
    owner = register(client, "duena@example.com")
    business = _business(client, owner, slug="clabe")
    business_id = business["id"]
    _staff(client, owner, business_id, "cocina@example.com", "cocina")
    _staff(client, owner, business_id, "caja@example.com", "caja")
    payload = {
        "alias": "Cuenta principal",
        "legal_name": "Tacos El Farol SA",
        "clabe": CLABE,
        "entity": "PERSON",
        "tax_id": None,
    }
    short = client.put(
        f"/api/v1/businesses/{business_id}/payout-account",
        json={**payload, "clabe": "01234567890123456"},
        headers=auth_headers(owner),
    )
    assert short.status_code == 400
    saved = client.put(
        f"/api/v1/businesses/{business_id}/payout-account",
        json=payload,
        headers=auth_headers(owner),
    )
    assert saved.status_code == 200, saved.text
    account = saved.json()["account"]
    assert account["codi_status"] == "stored"
    assert account["clabe_last4"] == CLABE[-4:]
    assert account["registered"] is False
    assert account["can_charge"] is False
    assert "clabe" not in account

    bad_digit = client.put(
        f"/api/v1/businesses/{business_id}/payout-account",
        json={**payload, "clabe": "012345678901234567"},
        headers=auth_headers(owner),
    )
    assert bad_digit.status_code == 400

    caja = _switch(client, owner, "caja@example.com")
    assert client.put(
        f"/api/v1/businesses/{business_id}/payout-account",
        json=payload,
        headers=auth_headers(caja),
    ).status_code == 403
    cocina = _switch(client, caja, "cocina@example.com")
    assert client.put(
        f"/api/v1/businesses/{business_id}/payout-account",
        json=payload,
        headers=auth_headers(cocina),
    ).status_code == 403
