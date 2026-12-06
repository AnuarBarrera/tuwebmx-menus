import json

import httpx

import app.pey as pey
from tests.conftest import auth_headers, register
from tests.test_orders import _business

CLABE = "012180001234567899"  # ejemplo del OpenAPI de Pey, con dígito verificador válido
ACCOUNT = "01JBAVWE4NS5TGXHWGMX3KH23Q"


class FakeBank:
    def __init__(self):
        self.registrations: list[dict] = []
        self.lookups = 0
        self.status = "PENDING"
        self.reject: str | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/bank-account":
            if self.reject:
                return httpx.Response(400, json={"error": {"message": self.reject, "type": "INVALID_CLABE"}})
            self.registrations.append(json.loads(request.content))
            return httpx.Response(200, json={"id": ACCOUNT, "codiStatus": "PENDING"})
        if request.method == "GET" and request.url.path == f"/bank-account/{ACCOUNT}":
            self.lookups += 1
            return httpx.Response(200, json={"id": ACCOUNT, "codiStatus": self.status, "clabe": CLABE})
        raise AssertionError(f"llamada inesperada a Pey: {request.method} {request.url}")


def _real(monkeypatch) -> FakeBank:
    fake = FakeBank()
    monkeypatch.setenv("PEY_API_KEY", "sk_test_no_real")
    monkeypatch.setattr(pey, "_transport", httpx.MockTransport(fake))
    return fake


def _payload(**extra) -> dict:
    return {"alias": "Cuenta", "legal_name": "Ana Pérez", "clabe": CLABE, "entity": "PERSON", **extra}


def _url(business_id: str) -> str:
    return f"/api/v1/businesses/{business_id}/payout-account"


def test_saving_a_clabe_registers_it_with_pey(client, monkeypatch):
    fake = _real(monkeypatch)
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    saved = client.put(_url(business["id"]), json=_payload(), headers=auth_headers(owner))
    assert saved.status_code == 200, saved.text
    account = saved.json()["account"]
    assert account["registered"] is True
    assert account["codi_status"] == "pending"
    assert account["can_charge"] is False
    assert fake.registrations == [{"alias": "Cuenta", "name": "Ana Pérez", "clabe": CLABE, "entity": "PERSON"}]

    # Guardar la misma CLABE otra vez no crea una segunda alta.
    again = client.put(_url(business["id"]), json=_payload(alias="Otra"), headers=auth_headers(owner))
    assert again.status_code == 200
    assert len(fake.registrations) == 1


def test_status_is_refreshed_from_pey_until_active(client, database, monkeypatch):
    fake = _real(monkeypatch)
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    client.put(_url(business["id"]), json=_payload(), headers=auth_headers(owner))
    from sqlalchemy import create_engine, text

    with create_engine(database).begin() as conn:
        conn.execute(text("UPDATE payout_accounts SET checked_at = now() - interval '5 minutes'"))
    fake.status = "ACTIVE"
    read = client.get(_url(business["id"]))
    assert read.status_code == 200
    assert read.json()["account"]["codi_status"] == "active"
    assert read.json()["account"]["can_charge"] is True
    assert fake.lookups == 1
    # Ya activa: no vuelve a preguntar.
    client.get(_url(business["id"]))
    assert fake.lookups == 1


def test_pey_rejection_is_shown_and_nothing_is_saved(client, monkeypatch):
    fake = _real(monkeypatch)
    fake.reject = "clabe is not valid"
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    saved = client.put(_url(business["id"]), json=_payload(), headers=auth_headers(owner))
    assert saved.status_code == 400
    assert "clabe is not valid" in saved.json()["detail"]
    assert client.get(_url(business["id"])).json()["account"] is None


def test_invalid_check_digit_never_reaches_pey(client, monkeypatch):
    fake = _real(monkeypatch)
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    bad = client.put(_url(business["id"]), json=_payload(clabe=CLABE[:-1] + "0"), headers=auth_headers(owner))
    assert bad.status_code == 400
    assert fake.registrations == []


def test_rfc_length_follows_the_entity(client, monkeypatch):
    _real(monkeypatch)
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    wrong = client.put(_url(business["id"]), json=_payload(tax_id="ABC123456XY1"), headers=auth_headers(owner))
    assert wrong.status_code == 400


def test_demo_business_never_registers_real_accounts(client, monkeypatch):
    fake = _real(monkeypatch)
    monkeypatch.setenv("DEMO_ENABLED", "true")
    monkeypatch.setenv("DEPLOYMENT_MODE", "saas")
    demo = client.post("/api/v1/auth/demo")
    assert demo.status_code in (200, 201), demo.text
    business_id = client.get("/api/v1/me").json()["memberships"][0]["business_id"]
    saved = client.put(_url(business_id), json=_payload(), headers=auth_headers(demo.json()))
    assert saved.status_code == 200, saved.text
    assert saved.json()["account"]["registered"] is False
    assert saved.json()["is_demo"] is True
    assert fake.registrations == []


def test_public_menu_says_whether_codi_is_available(client, database, monkeypatch):
    _real(monkeypatch)
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    menu = f"/api/v1/public/menus/{business['slug']}"
    assert client.get(menu).json()["accepts_codi"] is False
    client.put(_url(business["id"]), json=_payload(), headers=auth_headers(owner))
    assert client.get(menu).json()["accepts_codi"] is False
    from sqlalchemy import create_engine, text

    with create_engine(database).begin() as conn:
        conn.execute(text("UPDATE payout_accounts SET codi_status = 'active'"))
    assert client.get(menu).json()["accepts_codi"] is True
