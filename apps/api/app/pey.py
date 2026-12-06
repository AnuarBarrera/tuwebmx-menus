"""Frontera con Pey. Solo usa endpoints y campos del OpenAPI oficial (docs.pey.mx/openapi.json).

- POST /codi/pn          envía la notificación push CoDi.
- GET  /transaction/{id} lee el estado (PENDING o PAID) de una transacción.
- POST /bank-account     da de alta la CLABE de un negocio (queda PENDING hasta que Banxico la activa).
- GET  /bank-account/{id} lee el estado CoDi de esa cuenta.
Los montos hacia Pey van en pesos MXN; dentro del sistema son centavos enteros.
"""

import base64
import hashlib
import hmac
import os
import time
from decimal import Decimal

import httpx

# Las pruebas inyectan aquí un httpx.MockTransport. En producción es None y se usa la red real.
_transport: httpx.BaseTransport | None = None

PUSH_EXPIRATION_SECONDS = 600  # Pey exige 360 o más.
SIGNATURE_TOLERANCE_SECONDS = 300


class PeyError(Exception):
    """Base de los errores del proveedor."""


class PeyRejected(PeyError):
    """Pey rechazó la solicitud: no se creó ningún cobro."""


class PeyUncertain(PeyError):
    """No sabemos si Pey creó el cobro (timeout, 5xx o respuesta ilegible). No reintentar."""


def api_key() -> str:
    return os.environ.get("PEY_API_KEY", "").strip()


def configured() -> bool:
    return bool(api_key())


def _client() -> httpx.Client:
    base = os.environ.get("PEY_API_BASE", "https://api.pey.mx").rstrip("/")
    return httpx.Client(
        base_url=base,
        headers={"Authorization": f"Bearer {api_key()}"},
        timeout=httpx.Timeout(20.0, connect=5.0),
        transport=_transport,
    )


def centavos_to_pesos(centavos: int) -> float:
    return centavos / 100


def pesos_to_centavos(value: object) -> int | None:
    """Convierte el monto en pesos de Pey a centavos. None si no es una cantidad exacta de centavos."""
    try:
        pesos = Decimal(str(value))
    except Exception:
        return None
    centavos = pesos * 100
    if centavos != centavos.to_integral_value():
        return None
    return int(centavos)


def create_push(
    *,
    amount_centavos: int,
    phone_number: str,
    concept: str,
    num_ref: str,
    bank_account_id: str | None,
    metadata: dict[str, str],
) -> dict:
    # Pey prohíbe amount 0 y expiración menor a 360. Se rechaza antes de salir a la red.
    if amount_centavos <= 0:
        raise PeyRejected("el importe debe ser mayor que cero")
    body: dict[str, object] = {
        "amount": centavos_to_pesos(amount_centavos),
        "phoneNumber": phone_number,
        "concept": concept,
        "expiration": PUSH_EXPIRATION_SECONDS,
        "numRef": num_ref,
        "metadata": metadata,
    }
    if bank_account_id:
        body["bankAccountId"] = bank_account_id
    try:
        with _client() as client:
            response = client.post("/codi/pn", json=body)
    except httpx.HTTPError as exc:
        raise PeyUncertain("sin respuesta de Pey") from exc
    if response.status_code == 200:
        try:
            data = response.json()
            transaction_id = data["transactionId"]
        except (ValueError, KeyError, TypeError) as exc:
            raise PeyUncertain("respuesta ilegible de Pey") from exc
        if not isinstance(transaction_id, str) or not transaction_id:
            raise PeyUncertain("respuesta sin transactionId")
        return {"transaction_id": transaction_id, "codi_id": data.get("codiId")}
    if response.status_code in (400, 401, 403, 404, 429, 503):
        raise PeyRejected(f"Pey respondió {response.status_code}")
    raise PeyUncertain(f"Pey respondió {response.status_code}")


def get_transaction(transaction_id: str) -> dict | None:
    """Devuelve {status, amount_centavos} o None si Pey no conoce la transacción."""
    try:
        with _client() as client:
            response = client.get(f"/transaction/{transaction_id}")
    except httpx.HTTPError as exc:
        raise PeyUncertain("sin respuesta de Pey") from exc
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise PeyUncertain(f"Pey respondió {response.status_code}")
    try:
        data = response.json()
        status = data["status"]
    except (ValueError, KeyError, TypeError) as exc:
        raise PeyUncertain("respuesta ilegible de Pey") from exc
    return {"status": status, "amount_centavos": pesos_to_centavos(data.get("amount"))}


BANK_STATUSES = {"PENDING": "pending", "PROCESSING": "processing", "ACTIVE": "active", "ERROR": "error"}


def _error_message(response: httpx.Response) -> str:
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return f"Pey respondió {response.status_code}"
    return str(message)[:200]


def _bank_result(response: httpx.Response) -> dict:
    try:
        data = response.json()
        account_id = data["id"]
        status = BANK_STATUSES[data["codiStatus"]]
    except (ValueError, KeyError, TypeError) as exc:
        raise PeyUncertain("respuesta ilegible de Pey") from exc
    if not isinstance(account_id, str) or not account_id:
        raise PeyUncertain("respuesta sin id de cuenta")
    error = data.get("errorMessage")
    return {"id": account_id, "codi_status": status, "error": str(error)[:200] if error else None}


def register_bank_account(*, alias: str, name: str, clabe: str, entity: str, tax_id: str | None) -> dict:
    body: dict[str, str] = {"alias": alias, "name": name, "clabe": clabe, "entity": entity}
    if tax_id:
        body["taxId"] = tax_id
    try:
        with _client() as client:
            response = client.post("/bank-account", json=body)
    except httpx.HTTPError as exc:
        raise PeyUncertain("sin respuesta de Pey") from exc
    if response.status_code == 200:
        return _bank_result(response)
    if 400 <= response.status_code < 500:
        raise PeyRejected(_error_message(response))
    raise PeyUncertain(f"Pey respondió {response.status_code}")


def get_bank_account(account_id: str) -> dict | None:
    try:
        with _client() as client:
            response = client.get(f"/bank-account/{account_id}")
    except httpx.HTTPError as exc:
        raise PeyUncertain("sin respuesta de Pey") from exc
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise PeyUncertain(f"Pey respondió {response.status_code}")
    return _bank_result(response)


def _secret_key(secret: str) -> bytes:
    raw = secret.strip()
    if raw.startswith("whsec_"):
        raw = raw[len("whsec_") :]
    try:
        return base64.b64decode(raw, validate=True)
    except ValueError:
        return raw.encode()


def verify_webhook(secret: str, headers, body: bytes, now: float | None = None) -> bool:
    """Firma Standard Webhooks: HMAC-SHA256 de "{webhook-id}.{webhook-timestamp}.{cuerpo}"."""
    message_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signatures = headers.get("webhook-signature")
    if not message_id or not timestamp or not signatures:
        return False
    try:
        sent_at = int(timestamp)
    except ValueError:
        return False
    if abs((now if now is not None else time.time()) - sent_at) > SIGNATURE_TOLERANCE_SECONDS:
        return False
    signed = f"{message_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(_secret_key(secret), signed, hashlib.sha256).digest()).decode()
    for part in signatures.split(" "):
        version, _, signature = part.partition(",")
        if version == "v1" and hmac.compare_digest(signature, expected):
            return True
    return False
