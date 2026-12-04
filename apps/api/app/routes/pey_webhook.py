import json
import logging
import os

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app import pey
from app.db import get_engine
from app.payments import settle_pey

router = APIRouter()
log = logging.getLogger("menus.pey_webhook")

_EVENT = "codi.pn.payment_received"


def _process(payload: dict) -> dict:
    transaction_id = payload.get("transactionId")
    if not isinstance(transaction_id, str) or not transaction_id:
        raise HTTPException(status_code=400, detail="evento sin transactionId")
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    with engine.begin() as conn:
        attempt = conn.execute(
            text(
                """
                SELECT id::text AS id, business_id::text AS business_id, pey_account_id, is_demo
                FROM payment_attempt_by_external_ref(:ref)
                """
            ),
            {"ref": transaction_id},
        ).mappings().first()
        if attempt is None:
            # La misma API key puede recibir pagos que no nacieron aquí. No es nuestro: se ignora.
            return {"status": "ignored"}
        expected_account = attempt["pey_account_id"] or os.environ.get("DEMO_PEY_BANK_ACCOUNT_ID", "").strip() or None
        sent_account = payload.get("bankAccountId")
        paid = pey.pesos_to_centavos(payload.get("amount"))
        if sent_account and expected_account and sent_account != expected_account:
            paid = None  # cuenta distinta a la del negocio: se trata como discrepancia
        outcome = settle_pey(
            conn,
            attempt_id=attempt["id"],
            business_id=attempt["business_id"],
            transaction_id=transaction_id,
            paid_centavos=paid,
        )
    log.info("webhook de Pey procesado: %s", outcome)
    return {"status": outcome}


@router.post("/webhooks/pey")
async def pey_webhook(request: Request) -> dict:
    secret = os.environ.get("PEY_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="webhook sin configurar")
    body = await request.body()
    if not pey.verify_webhook(secret, request.headers, body):
        # Se registra solo qué encabezados llegaron, nunca la firma ni el secreto.
        log.warning(
            "webhook de Pey rechazado; encabezados presentes: %s",
            sorted(name for name in request.headers if name.startswith("webhook-")),
        )
        raise HTTPException(status_code=401, detail="firma inválida")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="cuerpo inválido") from exc
    if not isinstance(payload, dict) or payload.get("type") != _EVENT:
        return {"status": "ignored"}
    return await run_in_threadpool(_process, payload)
