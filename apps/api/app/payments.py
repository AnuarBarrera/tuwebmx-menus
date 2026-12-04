"""Confirmación y conciliación de cobros Pey.

El webhook (firma verificada) y la consulta a GET /transaction/{id} confirman por el mismo camino,
`settle_pey`. La clave de deduplicación es la transacción de Pey, así que un pago nunca se procesa dos veces.
"""

import logging

from sqlalchemy import text

from app import pey
from app.db import get_engine, set_context

log = logging.getLogger("menus.payments")

CHECK_EVERY_SECONDS = 5
STALE_CREATED_SECONDS = 120
EXPIRY_GRACE_SECONDS = 120


def settle_pey(
    conn, *, attempt_id: str, business_id: str, transaction_id: str, paid_centavos: int | None
) -> str:
    """Registra un pago de Pey. Devuelve el resultado: confirmed, confirmed_late, confirmed_order_closed,
    amount_mismatch, duplicate_payment o duplicate."""
    set_context(conn, business_id=business_id, user_id=None, access="member")
    attempt = conn.execute(
        text(
            """
            SELECT order_id::text AS order_id, status, amount_centavos
            FROM payment_attempts
            WHERE id = :id AND business_id = :business_id
            FOR UPDATE
            """
        ),
        {"id": attempt_id, "business_id": business_id},
    ).mappings().first()
    if attempt is None:
        return "unknown_attempt"
    order = conn.execute(
        text("SELECT status FROM orders WHERE id = :id AND business_id = :business_id FOR UPDATE"),
        {"id": attempt["order_id"], "business_id": business_id},
    ).mappings().first()
    order_open = order is not None and order["status"] == "awaiting_payment"

    if paid_centavos is None or paid_centavos != attempt["amount_centavos"]:
        outcome = "amount_mismatch"
    elif attempt["status"] == "confirmed":
        outcome = "duplicate_payment"
    elif not order_open:
        outcome = "confirmed_order_closed"
    elif attempt["status"] in {"expired", "failed"}:
        outcome = "confirmed_late"
    else:
        outcome = "confirmed"

    inserted = conn.execute(
        text(
            """
            INSERT INTO payment_events (id, business_id, attempt_id, provider, dedupe_key, status)
            VALUES (gen_random_uuid(), :business_id, :attempt_id, 'pey', :dedupe_key, :status)
            ON CONFLICT (dedupe_key) DO NOTHING
            """
        ),
        {
            "business_id": business_id,
            "attempt_id": attempt_id,
            "dedupe_key": f"pey-confirm:{transaction_id}",
            "status": outcome,
        },
    )
    if inserted.rowcount == 0:
        return "duplicate"

    if outcome in {"confirmed", "confirmed_late", "confirmed_order_closed"}:
        conn.execute(
            text(
                """
                UPDATE payment_attempts
                SET status = 'confirmed', detail = NULL, updated_at = now()
                WHERE id = :id AND business_id = :business_id
                """
            ),
            {"id": attempt_id, "business_id": business_id},
        )
        if order_open:
            conn.execute(
                text(
                    """
                    UPDATE orders SET status = 'paid', updated_at = now()
                    WHERE id = :id AND business_id = :business_id AND status = 'awaiting_payment'
                    """
                ),
                {"id": attempt["order_id"], "business_id": business_id},
            )
    elif outcome == "amount_mismatch":
        # Llegó dinero por un importe distinto: no se marca pagado, se escala para revisión manual.
        conn.execute(
            text(
                """
                UPDATE payment_attempts
                SET status = 'unknown', detail = 'importe distinto al del pedido', updated_at = now()
                WHERE id = :id AND business_id = :business_id AND status <> 'confirmed'
                """
            ),
            {"id": attempt_id, "business_id": business_id},
        )
    return outcome


def reconcile(business_id: str, order_id: str | None = None, limit: int = 5) -> None:
    """Consulta a Pey los cobros abiertos de un negocio (o de un pedido) y aplica el resultado."""
    engine = get_engine()
    if engine is None or not pey.configured():
        return
    with engine.begin() as conn:
        set_context(conn, business_id=business_id, user_id=None, access="member")
        conn.execute(
            text(
                f"""
                UPDATE payment_attempts
                SET status = 'unknown', detail = 'sin respuesta del proveedor', updated_at = now()
                WHERE business_id = :business_id AND provider = 'pey' AND status = 'created'
                  AND external_ref IS NULL
                  AND created_at < now() - interval '{STALE_CREATED_SECONDS} seconds'
                """
            ),
            {"business_id": business_id},
        )
        rows = conn.execute(
            text(
                f"""
                SELECT id::text AS id, external_ref, status,
                       COALESCE(expires_at < now() - interval '{EXPIRY_GRACE_SECONDS} seconds', false) AS overdue
                FROM payment_attempts
                WHERE business_id = :business_id AND provider = 'pey'
                  AND status IN ('pending', 'unknown') AND external_ref IS NOT NULL
                  AND (CAST(:order_id AS uuid) IS NULL OR order_id = CAST(:order_id AS uuid))
                  AND (checked_at IS NULL OR checked_at < now() - interval '{CHECK_EVERY_SECONDS} seconds')
                ORDER BY created_at
                LIMIT :limit
                FOR UPDATE SKIP LOCKED
                """
            ),
            {"business_id": business_id, "order_id": order_id, "limit": limit},
        ).mappings().all()
        rows = [dict(row) for row in rows]
        for row in rows:
            conn.execute(
                text("UPDATE payment_attempts SET checked_at = now() WHERE id = :id AND business_id = :business_id"),
                {"id": row["id"], "business_id": business_id},
            )

    for row in rows:
        try:
            found = pey.get_transaction(row["external_ref"])
        except pey.PeyError:
            log.warning("consulta a Pey sin respuesta para el intento %s", row["id"])
            continue
        with engine.begin() as conn:
            if found is not None and found["status"] == "PAID":
                outcome = settle_pey(
                    conn,
                    attempt_id=row["id"],
                    business_id=business_id,
                    transaction_id=row["external_ref"],
                    paid_centavos=found["amount_centavos"],
                )
                log.info("intento %s conciliado: %s", row["id"], outcome)
            elif row["overdue"]:
                set_context(conn, business_id=business_id, user_id=None, access="member")
                conn.execute(
                    text(
                        """
                        UPDATE payment_attempts
                        SET status = 'expired', detail = 'venció sin pago', updated_at = now()
                        WHERE id = :id AND business_id = :business_id AND status IN ('pending', 'unknown')
                        """
                    ),
                    {"id": row["id"], "business_id": business_id},
                )
