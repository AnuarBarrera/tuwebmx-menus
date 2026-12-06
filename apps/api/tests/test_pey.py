import base64
import hashlib
import hmac
import json
import time

import httpx
from sqlalchemy import create_engine, text

import app.pey as pey
from tests.conftest import register
from tests.test_orders import _business, _open_all_week, _order, _product

SECRET = "whsec_" + base64.b64encode(b"clave-de-prueba-del-webhook").decode()
PHONE = "5512346789"
ACCOUNT = "01JBAVWE4NS5TGXHWGMX3KH23Q"


class FakePey:
    """Servidor falso de Pey. Registra cada llamada para poder afirmar sobre ella."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.push_status = 200
        self.transactions: dict[str, dict] = {}
        self._counter = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        assert request.headers["authorization"] == "Bearer sk_test_no_real"
        if request.method == "POST" and request.url.path == "/codi/pn":
            if self.push_status != 200:
                return httpx.Response(self.push_status, json={"error": {"message": "x"}})
            self._counter += 1
            return httpx.Response(200, json={"transactionId": f"01TX{self._counter:04d}", "codiId": "1" * 20})
        if request.method == "GET" and request.url.path.startswith("/transaction/"):
            found = self.transactions.get(request.url.path.rsplit("/", 1)[1])
            if found is None:
                return httpx.Response(404, json={"error": {"message": "no existe"}})
            return httpx.Response(200, json=found)
        raise AssertionError(f"llamada inesperada a Pey: {request.method} {request.url}")

    def pushes(self) -> list[dict]:
        return [json.loads(c.content) for c in self.calls if c.url.path == "/codi/pn"]

    def lookups(self) -> int:
        return sum(1 for c in self.calls if c.method == "GET")


def _real(monkeypatch) -> FakePey:
    fake = FakePey()
    monkeypatch.setenv("PEY_API_KEY", "sk_test_no_real")
    monkeypatch.setenv("PEY_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(pey, "_transport", httpx.MockTransport(fake))
    return fake


def _signed(body: bytes, *, message_id: str = "msg_1", timestamp: int | None = None, secret: str = SECRET) -> dict:
    stamp = int(time.time()) if timestamp is None else timestamp
    raw = secret[len("whsec_") :]
    digest = hmac.new(base64.b64decode(raw), f"{message_id}.{stamp}.".encode() + body, hashlib.sha256).digest()
    return {
        "webhook-id": message_id,
        "webhook-timestamp": str(stamp),
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
        "content-type": "application/json",
    }


def _event(transaction_id: str, amount: float, **extra) -> bytes:
    payload = {"type": "codi.pn.payment_received", "transactionId": transaction_id, "amount": amount, **extra}
    return json.dumps(payload).encode()


def _sql(database: str, statement: str, **params):
    with create_engine(database).begin() as conn:
        return conn.execute(text(statement), params)


def _shop(client, database, *, price: int = 3500, with_account: bool = True):
    owner = register(client, "duena@example.com")
    business = _business(client, owner)
    _open_all_week(client, owner, business["id"])
    product = _product(client, owner, business["id"], price_centavos=price)
    if with_account:
        _sql(
            database,
            """
            INSERT INTO payout_accounts (id, business_id, alias, legal_name, clabe, entity, codi_status, pey_account_id)
            VALUES (gen_random_uuid(), :b, 'Cuenta', 'Dueña', '012345678901234567', 'PERSON', 'active', :acct)
            """,
            b=business["id"],
            acct=ACCOUNT,
        )
    return owner, business, product


def _start(client, slug: str, product: str, key: str = "k1", phone: str = PHONE):
    order = _order(client, slug, product, key=key)
    assert order.status_code == 201, order.text
    token = order.json()["token"]
    response = client.post(f"/api/v1/public/orders/{token}/payment-attempts", json={"phone_number": phone})
    return token, response


def _order_status(client, token: str) -> str:
    return client.get(f"/api/v1/public/orders/{token}").json()["status"]


def test_real_push_uses_the_documented_contract(client, database, monkeypatch):
    fake = _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, response = _start(client, business["slug"], product)
    assert response.status_code == 201, response.text
    payment = response.json()
    assert payment["status"] == "pending" and payment["real"] is True and payment["simulation"] is False

    [push] = fake.pushes()
    assert push["amount"] == 35.0  # pesos, no centavos
    assert push["phoneNumber"] == PHONE
    assert push["bankAccountId"] == ACCOUNT
    assert push["expiration"] >= 360
    assert push["numRef"] == "1"
    assert set(push["metadata"]) == {"orderId", "attemptId"}
    ref = _sql(database, "SELECT external_ref FROM payment_attempts").scalar_one()
    assert ref == "01TX0001"
    assert _order_status(client, token) == "awaiting_payment"


def test_real_charge_needs_an_active_account(client, database, monkeypatch):
    fake = _real(monkeypatch)
    _, business, product = _shop(client, database, with_account=False)
    _, response = _start(client, business["slug"], product)
    assert response.status_code == 409
    assert fake.calls == []


def test_uncertain_answer_becomes_unknown_and_never_charges_twice(client, database, monkeypatch):
    fake = _real(monkeypatch)
    fake.push_status = 500
    _, business, product = _shop(client, database)
    token, response = _start(client, business["slug"], product)
    assert response.status_code == 201 and response.json()["status"] == "unknown"
    again = client.post(f"/api/v1/public/orders/{token}/payment-attempts", json={"phone_number": PHONE})
    assert again.status_code == 200 and again.json()["status"] == "unknown"
    assert len(fake.pushes()) == 1


def test_rejected_push_fails_and_can_be_retried(client, database, monkeypatch):
    fake = _real(monkeypatch)
    fake.push_status = 400
    _, business, product = _shop(client, database)
    token, response = _start(client, business["slug"], product)
    assert response.status_code == 502
    assert client.get(f"/api/v1/public/orders/{token}").json()["payment"]["status"] == "failed"
    fake.push_status = 200
    retry = client.post(f"/api/v1/public/orders/{token}/payment-attempts", json={"phone_number": PHONE})
    assert retry.status_code == 201 and retry.json()["status"] == "pending"


def test_signed_webhook_confirms_and_replay_is_harmless(client, database, monkeypatch):
    _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, _ = _start(client, business["slug"], product)
    body = _event("01TX0001", 35.0, bankAccountId=ACCOUNT)

    first = client.post("/api/v1/webhooks/pey", content=body, headers=_signed(body))
    assert first.status_code == 200 and first.json() == {"status": "confirmed"}
    assert _order_status(client, token) == "paid"

    replay = client.post("/api/v1/webhooks/pey", content=body, headers=_signed(body))
    assert replay.json() == {"status": "duplicate"}
    events = _sql(database, "SELECT count(*) FROM payment_events WHERE provider = 'pey'").scalar_one()
    assert events == 1


def test_webhook_rejects_bad_signature_stale_timestamp_and_missing_secret(client, database, monkeypatch):
    _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, _ = _start(client, business["slug"], product)
    body = _event("01TX0001", 35.0)

    forged = _signed(body, secret="whsec_" + base64.b64encode(b"otra-clave").decode())
    assert client.post("/api/v1/webhooks/pey", content=body, headers=forged).status_code == 401
    tampered = _event("01TX0001", 1.0)
    assert client.post("/api/v1/webhooks/pey", content=tampered, headers=_signed(body)).status_code == 401
    old = _signed(body, timestamp=int(time.time()) - 3600)
    assert client.post("/api/v1/webhooks/pey", content=body, headers=old).status_code == 401
    assert client.post("/api/v1/webhooks/pey", content=body).status_code == 401
    assert _order_status(client, token) == "awaiting_payment"

    monkeypatch.setenv("PEY_WEBHOOK_SECRET", "")
    assert client.post("/api/v1/webhooks/pey", content=body, headers=_signed(body)).status_code == 503


def test_webhook_with_wrong_amount_or_account_does_not_pay_the_order(client, database, monkeypatch):
    _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, _ = _start(client, business["slug"], product)
    short = _event("01TX0001", 10.0)
    result = client.post("/api/v1/webhooks/pey", content=short, headers=_signed(short))
    assert result.json() == {"status": "amount_mismatch"}
    assert _order_status(client, token) == "awaiting_payment"
    assert client.get(f"/api/v1/public/orders/{token}").json()["payment"]["status"] == "unknown"

    token2, _ = _start(client, business["slug"], product, key="k2", phone="5598765432")
    foreign = _event("01TX0002", 35.0, bankAccountId="01OTRACUENTA")
    result = client.post("/api/v1/webhooks/pey", content=foreign, headers=_signed(foreign, message_id="msg_2"))
    assert result.json() == {"status": "amount_mismatch"}
    assert _order_status(client, token2) == "awaiting_payment"


def test_webhook_ignores_other_events_and_unknown_transactions(client, database, monkeypatch):
    _real(monkeypatch)
    _shop(client, database)
    body = _event("01DESCONOCIDA", 35.0)
    assert client.post("/api/v1/webhooks/pey", content=body, headers=_signed(body)).json() == {"status": "ignored"}
    other = json.dumps({"type": "codi.qr.payment_received", "transactionId": "x"}).encode()
    assert client.post("/api/v1/webhooks/pey", content=other, headers=_signed(other)).json() == {"status": "ignored"}


def test_polling_confirms_through_get_transaction_when_the_webhook_never_arrives(client, database, monkeypatch):
    fake = _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, _ = _start(client, business["slug"], product)

    fake.transactions["01TX0001"] = {"id": "01TX0001", "status": "PENDING", "amount": 35}
    assert _order_status(client, token) == "awaiting_payment"
    assert fake.lookups() == 1
    assert _order_status(client, token) == "awaiting_payment"
    assert fake.lookups() == 1  # se espera unos segundos entre consultas

    _sql(database, "UPDATE payment_attempts SET checked_at = now() - interval '1 minute'")
    fake.transactions["01TX0001"] = {"id": "01TX0001", "status": "PAID", "amount": 35}
    assert _order_status(client, token) == "paid"


def test_polling_with_wrong_amount_does_not_pay(client, database, monkeypatch):
    fake = _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, _ = _start(client, business["slug"], product)
    fake.transactions["01TX0001"] = {"id": "01TX0001", "status": "PAID", "amount": 0.01}
    assert _order_status(client, token) == "awaiting_payment"


def test_expired_push_can_be_retried_and_a_late_payment_is_still_credited(client, database, monkeypatch):
    fake = _real(monkeypatch)
    _, business, product = _shop(client, database)
    token, _ = _start(client, business["slug"], product)
    fake.transactions["01TX0001"] = {"id": "01TX0001", "status": "PENDING", "amount": 35}
    _sql(database, "UPDATE payment_attempts SET expires_at = now() - interval '10 minutes', checked_at = NULL")

    assert client.get(f"/api/v1/public/orders/{token}").json()["payment"]["status"] == "expired"
    retry = client.post(f"/api/v1/public/orders/{token}/payment-attempts", json={"phone_number": PHONE})
    assert retry.status_code == 201 and retry.json()["status"] == "pending"

    late = _event("01TX0001", 35.0)
    result = client.post("/api/v1/webhooks/pey", content=late, headers=_signed(late))
    assert result.json() == {"status": "confirmed_late"}
    assert _order_status(client, token) == "paid"


def _demo_menu(client, monkeypatch) -> dict:
    monkeypatch.setenv("DEMO_ENABLED", "true")
    assert client.post("/api/v1/auth/demo").status_code == 201
    slug = client.get("/api/v1/me").json()["memberships"][0]["slug"]
    menu = client.get(f"/api/v1/public/menus/{slug}").json()
    products = {p["name"]: p["id"] for c in menu["categories"] for p in c["products"]}
    return {"slug": slug, "products": products}


def test_demo_charges_one_real_peso_whatever_the_order_total(client, database, monkeypatch):
    fake = _real(monkeypatch)
    demo = _demo_menu(client, monkeypatch)
    menu = client.get(f"/api/v1/public/menus/{demo['slug']}").json()
    assert menu["is_demo"] is True and menu["demo_charge_centavos"] == 100

    token, expensive = _start(client, demo["slug"], demo["products"]["Taco al pastor"])
    assert expensive.status_code == 201
    payment = expensive.json()
    assert payment["real"] is True and payment["simulation"] is False
    assert payment["amount_centavos"] == 100
    [push] = fake.pushes()
    assert push["amount"] == 1.0  # el pedido vale $35, pero la demo solo cobra un peso
    assert "bankAccountId" not in push  # sin cuenta configurada: cae en la cuenta ligada a la API key

    # El peso real confirma el pedido completo.
    body = _event("01TX0001", 1.0)
    assert client.post("/api/v1/webhooks/pey", content=body, headers=_signed(body)).status_code == 200
    assert _order_status(client, token) == "paid"


def test_demo_uses_the_configured_bank_account(client, database, monkeypatch):
    fake = _real(monkeypatch)
    monkeypatch.setenv("DEMO_PEY_BANK_ACCOUNT_ID", ACCOUNT)
    demo = _demo_menu(client, monkeypatch)
    _start(client, demo["slug"], demo["products"]["Taco de prueba"])
    assert fake.pushes()[0]["bankAccountId"] == ACCOUNT


def test_a_phone_gets_a_limited_number_of_real_pushes_per_hour(client, database, monkeypatch):
    fake = _real(monkeypatch)
    monkeypatch.setenv("PEY_PHONE_LIMIT_PER_HOUR", "2")
    demo = _demo_menu(client, monkeypatch)
    taco = demo["products"]["Taco de prueba"]
    codes = [_start(client, demo["slug"], taco, key=f"k{i}")[1].status_code for i in range(3)]
    assert codes == [201, 201, 429]
    assert len(fake.pushes()) == 2
    _, other_phone = _start(client, demo["slug"], demo["products"]["Taco de prueba"], key="k9", phone="5500000001")
    assert other_phone.status_code == 201


def test_the_global_hourly_cap_stops_real_pushes(client, database, monkeypatch):
    fake = _real(monkeypatch)
    monkeypatch.setenv("PEY_GLOBAL_LIMIT_PER_HOUR", "1")
    demo = _demo_menu(client, monkeypatch)
    _, first = _start(client, demo["slug"], demo["products"]["Taco de prueba"], key="a", phone="5500000001")
    _, second = _start(client, demo["slug"], demo["products"]["Taco de prueba"], key="b", phone="5500000002")
    assert (first.status_code, second.status_code) == (201, 429)
    assert len(fake.pushes()) == 1


def test_without_a_key_everything_stays_simulated(client, database, monkeypatch):
    _, business, product = _shop(client, database, with_account=False)
    _, response = _start(client, business["slug"], product)
    assert response.status_code == 201
    assert response.json()["simulation"] is True


def test_webhook_signature_helper_matches_standard_webhooks():
    body = b'{"a":1}'
    headers = _signed(body, message_id="msg_x", timestamp=1_700_000_000)
    assert pey.verify_webhook(SECRET, headers, body, now=1_700_000_100)
    assert not pey.verify_webhook(SECRET, headers, body + b" ", now=1_700_000_100)
    assert not pey.verify_webhook(SECRET, headers, body, now=1_700_001_000)
    # Pey puede mandar varias firmas separadas por espacio; basta con que una coincida.
    both = {**headers, "webhook-signature": "v1,AAAA " + headers["webhook-signature"]}
    assert pey.verify_webhook(SECRET, both, body, now=1_700_000_100)
