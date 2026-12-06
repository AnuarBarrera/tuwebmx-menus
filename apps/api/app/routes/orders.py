import os
import re
import secrets
from datetime import UTC, date, datetime, time
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import payments, pey
from app.access import current_actor, membership_role, require_csrf
from app.db import get_engine, set_context
from app.hours import Interval, is_open

router = APIRouter()

_MAX_CENTAVOS = 2_147_483_647
_PHONE = re.compile(r"^[0-9]{10}$")
_ORDER_ROLES = {"owner", "caja", "cocina"}
_CASH_ROLES = {"owner", "caja"}
_FORWARD = {
    "paid": "preparing",
    "preparing": "ready",
    "ready": "completed",
}


class OrderLineIn(BaseModel):
    product_id: UUID
    quantity: int = Field(gt=0)


class OrderIn(BaseModel):
    lines: list[OrderLineIn] = Field(min_length=1)
    customer_alias: str | None = Field(default=None, max_length=120)
    service_ref: str | None = Field(default=None, max_length=120)
    expected_total_centavos: int | None = Field(default=None, ge=0)


class TransitionIn(BaseModel):
    to_status: str


class PaymentAttemptIn(BaseModel):
    phone_number: str


class CashSaleIn(BaseModel):
    concept: str = Field(min_length=1, max_length=120)
    amount_centavos: int = Field(ge=0, le=_MAX_CENTAVOS)


def _engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _as_time(value: object) -> time:
    if isinstance(value, time):
        return value.replace(tzinfo=None)
    return time.fromisoformat(str(value))


def _member(
    request: Request,
    business_id: UUID,
    *,
    write: bool,
    roles: set[str] | None = None,
) -> str:
    actor = current_actor(request)
    if write:
        require_csrf(request, actor)
    role = membership_role(actor.user_id, business_id)
    if role not in (roles or _ORDER_ROLES):
        raise HTTPException(status_code=403, detail="sin permiso")
    return actor.user_id


def _mask_phone(phone: object) -> str | None:
    if phone is None:
        return None
    digits = str(phone)
    return digits[-4:]


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


# Topes del cobro real. Los cobros de un negocio demo por encima del tope se simulan.
def demo_charge_centavos() -> int:
    return _demo_real_max_centavos()


def _demo_real_max_centavos() -> int:
    return _int_env("DEMO_REAL_MAX_CENTAVOS", 100)


def _phone_limit_per_hour() -> int:
    return _int_env("PEY_PHONE_LIMIT_PER_HOUR", 3)


def _global_limit_per_hour() -> int:
    return _int_env("PEY_GLOBAL_LIMIT_PER_HOUR", 60)


def _attempt_out(row) -> dict:
    provider = row["provider"]
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "provider": provider,
        "amount_centavos": row["amount_centavos"],
        "simulation": provider == "fake",
        "real": provider == "pey",
        "phone_number": _mask_phone(row["phone_number"]),
    }


def _member_order(row) -> dict:
    created_at = row["created_at"]
    return {
        "id": str(row["id"]),
        "order_number": row["order_number"],
        "status": row["status"],
        "total_centavos": row["total_centavos"],
        "customer_alias": row["customer_alias"],
        "service_ref": row["service_ref"],
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
    }


def _next_order_number(conn, business_id: str, timezone: str) -> tuple[date, int]:
    service_date = conn.execute(
        text("SELECT (now() AT TIME ZONE :timezone)::date"),
        {"timezone": timezone},
    ).scalar_one()
    conn.execute(
        text(
            """
            SELECT pg_advisory_xact_lock(
              hashtext(:business_id),
              hashtext(CAST(:service_date AS text))
            )
            """
        ),
        {"business_id": business_id, "service_date": service_date},
    )
    current = conn.execute(
        text(
            """
            SELECT COALESCE(MAX(order_number), 0)
            FROM orders
            WHERE business_id = :business_id
              AND service_date = CAST(:service_date AS date)
            """
        ),
        {"business_id": business_id, "service_date": service_date},
    ).scalar_one()
    return service_date, int(current) + 1


def _public_order(conn, token: str) -> dict:
    order = conn.execute(
        text(
            """
            SELECT id::text AS id, business_id::text AS business_id, status,
                   total_centavos, currency, customer_alias, service_ref, order_number
            FROM order_by_public_token(:token)
            """
        ),
        {"token": token},
    ).mappings().first()
    if order is None:
        raise HTTPException(status_code=404, detail="pedido no encontrado")
    if order["status"] == "completed":
        raise HTTPException(status_code=404, detail="pedido entregado")
    set_context(conn, business_id=order["business_id"], user_id=None, access="checkout")
    lines = conn.execute(
        text(
            """
            SELECT name, quantity, unit_price_centavos, subtotal_centavos
            FROM order_lines_by_token(:token)
            """
        ),
        {"token": token},
    ).mappings().all()
    payment = conn.execute(
        text(
            """
            SELECT id::text AS id, status, provider, amount_centavos, phone_number
            FROM payment_attempts
            WHERE order_id = :order_id AND business_id = :business_id
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ),
        {"order_id": order["id"], "business_id": order["business_id"]},
    ).mappings().first()
    return {
        "token": token,
        "status": order["status"],
        "total_centavos": order["total_centavos"],
        "currency": str(order["currency"]).strip(),
        "customer_alias": order["customer_alias"],
        "order_number": order["order_number"],
        "service_ref": order["service_ref"],
        "lines": [dict(row) for row in lines],
        "payment": None if payment is None else _attempt_out(payment),
    }


def _constraint_name(exc: IntegrityError) -> str:
    diag = getattr(getattr(exc, "orig", None), "diag", None)
    name = getattr(diag, "constraint_name", None)
    if name:
        return name
    message = str(getattr(exc, "orig", exc))
    if "orders_business_id_idempotency_key_key" in message:
        return "orders_business_id_idempotency_key_key"
    if "orders_public_token_key" in message:
        return "orders_public_token_key"
    return ""


def _load_order(conn, token: str):
    order = conn.execute(
        text(
            """
            SELECT id::text AS id, business_id::text AS business_id, status, total_centavos
            FROM order_by_public_token(:token)
            """
        ),
        {"token": token},
    ).mappings().first()
    if order is None:
        raise HTTPException(status_code=404, detail="pedido no encontrado")
    # Checkout cannot see orders: Postgres applies SELECT policies to UPDATE.
    set_context(conn, business_id=order["business_id"], user_id=None, access="member")
    locked = conn.execute(
        text(
            """
            SELECT status, total_centavos
            FROM orders
            WHERE id = :id AND business_id = :business_id
            FOR UPDATE
            """
        ),
        {"id": order["id"], "business_id": order["business_id"]},
    ).mappings().first()
    if locked is None:
        raise HTTPException(status_code=404, detail="pedido no encontrado")
    set_context(conn, business_id=order["business_id"], user_id=None, access="checkout")
    return order, locked


@router.post("/public/menus/{slug}/orders", status_code=201)
def create_public_order(slug: str, body: OrderIn, request: Request, response: Response) -> dict:
    key = request.headers.get("idempotency-key", "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="falta la clave de idempotencia")
    if len(key) > 80:
        raise HTTPException(status_code=400, detail="la clave de idempotencia admite hasta 80 caracteres")
    quantities: dict[str, int] = {}
    product_order: list[str] = []
    for line in body.lines:
        product_id = str(line.product_id)
        if product_id not in quantities:
            product_order.append(product_id)
            quantities[product_id] = 0
        quantities[product_id] += line.quantity
    with _engine().begin() as conn:
        business_id = conn.execute(
            text("SELECT resolve_public_business(:slug)"),
            {"slug": slug},
        ).scalar()
        if business_id is None:
            raise HTTPException(status_code=404, detail="menú no encontrado")
        business_id = str(business_id)
        set_context(conn, business_id=business_id, user_id=None, access="member")
        stored = conn.execute(
            text(
                """
                SELECT id::text AS id, public_token, total_centavos
                FROM orders
                WHERE business_id = :business_id AND idempotency_key = :idempotency_key
                """
            ),
            {"business_id": business_id, "idempotency_key": key},
        ).mappings().first()
        if stored is not None:
            stored_lines = conn.execute(
                text(
                    """
                    SELECT product_id::text AS product_id, quantity
                    FROM order_lines
                    WHERE order_id = :order_id AND business_id = :business_id
                    """
                ),
                {"order_id": stored["id"], "business_id": business_id},
            ).mappings().all()
            stored_quantities: dict[str, int] = {}
            for row in stored_lines:
                if row["product_id"] is None:
                    raise HTTPException(status_code=409, detail="la clave de idempotencia ya se usó con otro pedido")
                stored_quantities[row["product_id"]] = stored_quantities.get(row["product_id"], 0) + row["quantity"]
            if stored_quantities != quantities:
                raise HTTPException(status_code=409, detail="la clave de idempotencia ya se usó con otro pedido")
            if (
                body.expected_total_centavos is not None
                and body.expected_total_centavos != stored["total_centavos"]
            ):
                raise HTTPException(status_code=409, detail="la clave de idempotencia ya se usó con otro total")
            response.status_code = 200
            return _public_order(conn, stored["public_token"])
        set_context(conn, business_id=business_id, user_id=None, access="public")
        business = conn.execute(
            text(
                """
                SELECT timezone, is_manually_closed
                FROM businesses
                WHERE id = :id
                """
            ),
            {"id": business_id},
        ).mappings().first()
        if business is None:
            raise HTTPException(status_code=404, detail="menú no encontrado")
        hours = conn.execute(
            text(
                """
                SELECT weekday, opens_local, closes_local
                FROM business_hours
                WHERE business_id = :id
                """
            ),
            {"id": business_id},
        ).mappings().all()
        intervals = [
            Interval(int(row["weekday"]), _as_time(row["opens_local"]), _as_time(row["closes_local"]))
            for row in hours
        ]
        open_now = is_open(
            intervals,
            manually_closed=business["is_manually_closed"],
            timezone=business["timezone"],
            now=datetime.now(UTC),
        )
        catalog = conn.execute(
            text(
                """
                SELECT id::text AS id, name, price_centavos, disponible
                FROM products
                WHERE business_id = :id
                """
            ),
            {"id": business_id},
        ).mappings().all()
        products = {row["id"]: row for row in catalog}
        priced: list[tuple[str, str, int, int, int]] = []
        total = 0
        unavailable: str | None = None
        for product_id in product_order:
            product = products.get(product_id)
            if product is None:
                raise HTTPException(status_code=409, detail="producto no disponible")
            if not product["disponible"]:
                unavailable = "producto agotado"
            quantity = quantities[product_id]
            subtotal = int(product["price_centavos"]) * quantity
            if subtotal > _MAX_CENTAVOS or total + subtotal > _MAX_CENTAVOS:
                raise HTTPException(status_code=400, detail="el total excede el máximo permitido")
            total += subtotal
            priced.append((product_id, product["name"], int(product["price_centavos"]), quantity, subtotal))
        if body.expected_total_centavos is not None and body.expected_total_centavos != total:
            raise HTTPException(status_code=409, detail=f"el total del servidor es {total}")
        set_context(conn, business_id=business_id, user_id=None, access="member")
        service_date, order_number = _next_order_number(conn, business_id, business["timezone"])
        set_context(conn, business_id=business_id, user_id=None, access="checkout")
        order_id = ""
        token = ""
        inserted = False
        conflict = ""
        for _attempt in range(2):
            order_id = str(uuid4())
            token = secrets.token_urlsafe(32)
            try:
                with conn.begin_nested():
                    conn.execute(
                        text(
                            """
                            INSERT INTO orders (
                              id, business_id, public_token, status, total_centavos, currency,
                              customer_alias, service_ref, idempotency_key, service_date, order_number
                            ) VALUES (
                              :id, :business_id, :public_token, 'awaiting_payment', :total_centavos, 'MXN',
                              :customer_alias, :service_ref, :idempotency_key, :service_date, :order_number
                            )
                            """
                        ),
                        {
                            "id": order_id,
                            "business_id": business_id,
                            "public_token": token,
                            "total_centavos": total,
                            "customer_alias": _blank_to_none(body.customer_alias),
                            "service_ref": _blank_to_none(body.service_ref),
                            "idempotency_key": key,
                            "service_date": service_date,
                            "order_number": order_number,
                        },
                    )
                inserted = True
                break
            except IntegrityError as exc:
                conflict = _constraint_name(exc)
                if conflict == "orders_business_id_idempotency_key_key":
                    break
                if conflict == "orders_public_token_key":
                    continue
                raise
        if not inserted and conflict != "orders_business_id_idempotency_key_key":
            raise HTTPException(status_code=503, detail="no se pudo crear el pedido")
        if not inserted:
            set_context(conn, business_id=business_id, user_id=None, access="member")
            stored = conn.execute(
                text(
                    """
                    SELECT public_token, total_centavos
                    FROM orders
                    WHERE business_id = :business_id AND idempotency_key = :idempotency_key
                    """
                ),
                {"business_id": business_id, "idempotency_key": key},
            ).mappings().first()
            if stored is None or stored["total_centavos"] != total:
                raise HTTPException(
                    status_code=409,
                    detail="la clave de idempotencia ya se usó con otro total",
                )
            response.status_code = 200
            return _public_order(conn, stored["public_token"])
        if not open_now:
            raise HTTPException(status_code=409, detail="el negocio está cerrado")
        if unavailable is not None:
            raise HTTPException(status_code=409, detail=unavailable)
        for product_id, name, unit_price, quantity, subtotal in priced:
            conn.execute(
                text(
                    """
                    INSERT INTO order_lines (
                      id, order_id, business_id, product_id, name,
                      unit_price_centavos, quantity, subtotal_centavos
                    ) VALUES (
                      :id, :order_id, :business_id, :product_id, :name,
                      :unit_price_centavos, :quantity, :subtotal_centavos
                    )
                    """
                ),
                {
                    "id": str(uuid4()),
                    "order_id": order_id,
                    "business_id": business_id,
                    "product_id": product_id,
                    "name": name,
                    "unit_price_centavos": unit_price,
                    "quantity": quantity,
                    "subtotal_centavos": subtotal,
                },
            )
        return _public_order(conn, token)


@router.get("/public/orders/{token}")
def get_public_order(token: str) -> dict:
    with _engine().begin() as conn:
        order = _public_order(conn, token)
        ids = conn.execute(
            text("SELECT id::text AS id, business_id::text AS business_id FROM order_by_public_token(:token)"),
            {"token": token},
        ).mappings().first()
    payment = order["payment"]
    if payment and payment["real"] and payment["status"] in {"created", "pending", "unknown"} and ids:
        payments.reconcile(ids["business_id"], ids["id"])
        with _engine().begin() as conn:
            return _public_order(conn, token)
    return order


def _payment_context(conn, order: dict) -> dict:
    """Datos del negocio y del pedido para decidir cómo se cobra. Necesita contexto de miembro."""
    set_context(conn, business_id=order["business_id"], user_id=None, access="member")
    business = conn.execute(
        text("SELECT name, is_demo FROM businesses WHERE id = :id"),
        {"id": order["business_id"]},
    ).mappings().first()
    payout = conn.execute(
        text("SELECT pey_account_id, codi_status FROM payout_accounts WHERE business_id = :id"),
        {"id": order["business_id"]},
    ).mappings().first()
    number = conn.execute(
        text("SELECT order_number FROM orders WHERE id = :id AND business_id = :business_id"),
        {"id": order["id"], "business_id": order["business_id"]},
    ).scalar_one()
    set_context(conn, business_id=order["business_id"], user_id=None, access="checkout")
    bank_account_id = None
    if payout is not None and payout["codi_status"] == "active" and payout["pey_account_id"]:
        bank_account_id = payout["pey_account_id"]
    return {
        "name": business["name"] if business else "",
        "is_demo": bool(business and business["is_demo"]),
        "bank_account_id": bank_account_id,
        "order_number": int(number),
    }


def _finish_attempt(
    business_id: str, attempt_id: str, status: str, *, external_ref: str | None = None, detail: str | None = None
) -> None:
    with _engine().begin() as conn:
        set_context(conn, business_id=business_id, user_id=None, access="member")
        conn.execute(
            text(
                """
                UPDATE payment_attempts
                SET status = :status, external_ref = :external_ref, detail = :detail, updated_at = now()
                WHERE id = :id AND business_id = :business_id AND status = 'created'
                """
            ),
            {
                "status": status,
                "external_ref": external_ref,
                "detail": detail,
                "id": attempt_id,
                "business_id": business_id,
            },
        )


@router.post("/public/orders/{token}/payment-attempts", status_code=201)
def create_payment_attempt(token: str, body: PaymentAttemptIn, response: Response) -> dict:
    phone = body.phone_number
    if _PHONE.fullmatch(phone) is None:
        raise HTTPException(status_code=400, detail="el teléfono debe tener 10 dígitos")
    with _engine().begin() as conn:
        order, locked = _load_order(conn, token)
        attempts = conn.execute(
            text(
                """
                SELECT id::text AS id, status, provider, amount_centavos, phone_number
                FROM payment_attempts
                WHERE order_id = :order_id AND business_id = :business_id
                ORDER BY created_at DESC, id DESC
                FOR UPDATE
                """
            ),
            {"order_id": order["id"], "business_id": order["business_id"]},
        ).mappings().all()
        if any(row["status"] == "confirmed" for row in attempts):
            raise HTTPException(status_code=409, detail="el pedido ya tiene un cobro confirmado")
        open_attempt = next((row for row in attempts if row["status"] in {"created", "pending", "unknown"}), None)
        if open_attempt is not None:
            response.status_code = 200
            return _attempt_out(open_attempt)
        if locked["status"] != "awaiting_payment":
            raise HTTPException(status_code=409, detail="el pedido no acepta un cobro")
        attempt_id = str(uuid4())
        amount_centavos = int(locked["total_centavos"])
        info = _payment_context(conn, order)
        real = pey.configured()
        if real and info["is_demo"]:
            # La demo nunca simula y nunca cobra de más: cualquier pedido se cobra con un CoDi real de prueba
            # por el tope (1 peso por omisión). El pedido queda pagado al confirmarse ese cobro.
            amount_centavos = min(amount_centavos, _demo_real_max_centavos())
        bank_account_id = None
        if real:
            if info["is_demo"]:
                # Demo: deposita en la cuenta indicada o, si no hay, en la cuenta ligada a la API key.
                bank_account_id = os.environ.get("DEMO_PEY_BANK_ACCOUNT_ID", "").strip() or None
            else:
                bank_account_id = info["bank_account_id"]
                if bank_account_id is None:
                    raise HTTPException(status_code=409, detail="este negocio aún no tiene una cuenta CoDi activa")
            usage = conn.execute(
                text("SELECT phone_count, global_count FROM pey_push_usage(:phone)"), {"phone": phone}
            ).one()
            if usage.phone_count >= _phone_limit_per_hour():
                raise HTTPException(status_code=429, detail="ya enviamos varios cobros a este celular, espera una hora")
            if usage.global_count >= _global_limit_per_hour():
                raise HTTPException(status_code=429, detail="demasiados cobros por ahora, intenta en unos minutos")
        conn.execute(
            text(
                """
                INSERT INTO payment_attempts (
                  id, business_id, order_id, provider, amount_centavos, currency,
                  status, idempotency_key, phone_number, expires_at
                ) VALUES (
                  :id, :business_id, :order_id, :provider, :amount_centavos, 'MXN',
                  :status, :idempotency_key, :phone_number,
                  CASE WHEN :provider = 'pey' THEN now() + make_interval(secs => :ttl) END
                )
                """
            ),
            {
                "id": attempt_id,
                "business_id": order["business_id"],
                "order_id": order["id"],
                "provider": "pey" if real else "fake",
                "status": "created" if real else "pending",
                "amount_centavos": amount_centavos,
                "idempotency_key": attempt_id,
                "phone_number": phone,
                "ttl": pey.PUSH_EXPIRATION_SECONDS,
            },
        )
    attempt = {
        "id": attempt_id,
        "provider": "pey" if real else "fake",
        "amount_centavos": amount_centavos,
        "phone_number": phone,
    }
    if not real:
        return _attempt_out({**attempt, "status": "pending"})

    # La intención ya quedó guardada. La llamada a Pey va fuera de cualquier transacción abierta.
    business_id = order["business_id"]
    try:
        result = pey.create_push(
            amount_centavos=amount_centavos,
            phone_number=phone,
            concept=f"Pedido {info['order_number']} {info['name']}"[:40],
            num_ref=str(info["order_number"])[:7],
            bank_account_id=bank_account_id,
            metadata={"orderId": order["id"], "attemptId": attempt_id},
        )
    except pey.PeyRejected as exc:
        _finish_attempt(business_id, attempt_id, "failed", detail=str(exc)[:200])
        raise HTTPException(status_code=502, detail="no pudimos enviar la notificación CoDi, intenta de nuevo") from exc
    except pey.PeyUncertain as exc:
        # No sabemos si Pey creó el cobro: queda unknown y no se emite otro hasta reconciliar.
        _finish_attempt(business_id, attempt_id, "unknown", detail=str(exc)[:200])
        return _attempt_out({**attempt, "status": "unknown"})
    _finish_attempt(business_id, attempt_id, "pending", external_ref=result["transaction_id"])
    return _attempt_out({**attempt, "status": "pending"})


@router.post("/public/orders/{token}/payment-attempts/{attempt_id}/simulate")
def simulate_payment(token: str, attempt_id: UUID) -> dict:
    with _engine().begin() as conn:
        order, locked = _load_order(conn, token)
        attempt = conn.execute(
            text(
                """
                SELECT id::text AS id, status, provider, amount_centavos, phone_number
                FROM payment_attempts
                WHERE id = :id AND order_id = :order_id AND business_id = :business_id
                FOR UPDATE
                """
            ),
            {
                "id": str(attempt_id),
                "order_id": order["id"],
                "business_id": order["business_id"],
            },
        ).mappings().first()
        if attempt is None or attempt["provider"] != "fake":
            raise HTTPException(status_code=404, detail="la simulación no existe para este cobro")
        if attempt["amount_centavos"] != locked["total_centavos"]:
            raise HTTPException(status_code=409, detail="el importe no coincide con el pedido")
        if attempt["status"] == "confirmed":
            return _attempt_out(attempt)
        if locked["status"] != "awaiting_payment" or attempt["status"] not in {"pending", "unknown"}:
            raise HTTPException(status_code=409, detail="el cobro no se puede confirmar")
        conn.execute(
            text(
                """
                UPDATE payment_attempts
                SET status = 'confirmed', updated_at = now()
                WHERE id = :id AND business_id = :business_id
                """
            ),
            {"id": attempt["id"], "business_id": order["business_id"]},
        )
        conn.execute(
            text(
                """
                INSERT INTO payment_events (id, business_id, attempt_id, provider, dedupe_key, status)
                VALUES (:id, :business_id, :attempt_id, 'fake', :dedupe_key, 'confirmed')
                """
            ),
            {
                "id": str(uuid4()),
                "business_id": order["business_id"],
                "attempt_id": attempt["id"],
                "dedupe_key": f"fake-confirm:{attempt['id']}",
            },
        )
        set_context(conn, business_id=order["business_id"], user_id=None, access="member")
        paid = conn.execute(
            text(
                """
                UPDATE orders
                SET status = 'paid', updated_at = now()
                WHERE id = :id AND business_id = :business_id AND status = 'awaiting_payment'
                """
            ),
            {"id": order["id"], "business_id": order["business_id"]},
        )
        if paid.rowcount != 1:
            raise HTTPException(status_code=409, detail="el cobro no se puede confirmar")
    return _attempt_out({**dict(attempt), "status": "confirmed"})


@router.get("/businesses/{business_id}/orders")
def list_orders(business_id: UUID, request: Request) -> list[dict]:
    user_id = _member(request, business_id, write=False)
    payments.reconcile(str(business_id))
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        rows = conn.execute(
            text(
                """
                SELECT id::text AS id, order_number, status, total_centavos,
                       customer_alias, service_ref, created_at
                FROM orders
                WHERE business_id = :business_id
                ORDER BY created_at DESC, id DESC
                """
            ),
            {"business_id": str(business_id)},
        ).mappings().all()
        # Lo que hay que preparar: cocina y caja necesitan ver los platillos, no solo el total.
        lines = conn.execute(
            text(
                """
                SELECT order_id::text AS order_id, name, quantity
                FROM order_lines
                WHERE business_id = :business_id
                ORDER BY id
                """
            ),
            {"business_id": str(business_id)},
        ).mappings().all()
    by_order: dict[str, list[dict]] = {}
    for line in lines:
        by_order.setdefault(line["order_id"], []).append({"name": line["name"], "quantity": line["quantity"]})
    return [{**_member_order(row), "lines": by_order.get(row["id"], [])} for row in rows]


@router.post("/businesses/{business_id}/orders/{order_id}/transition")
def transition_order(
    business_id: UUID, order_id: UUID, body: TransitionIn, request: Request
) -> dict:
    user_id = _member(request, business_id, write=True)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        order = conn.execute(
            text(
                """
                SELECT id::text AS id, order_number, status, total_centavos,
                       customer_alias, service_ref, created_at
                FROM orders
                WHERE id = :id AND business_id = :business_id
                FOR UPDATE
                """
            ),
            {"id": str(order_id), "business_id": str(business_id)},
        ).mappings().first()
        if order is None:
            raise HTTPException(status_code=404, detail="pedido no encontrado")
        target = body.to_status
        if order["status"] == "awaiting_payment" and target == "cancelled":
            blocking = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM payment_attempts
                    WHERE order_id = :id
                      AND business_id = :business_id
                      AND status IN ('confirmed', 'pending', 'unknown')
                    LIMIT 1
                    """
                ),
                {"id": str(order_id), "business_id": str(business_id)},
            ).first()
            if blocking is not None:
                raise HTTPException(
                    status_code=409,
                    detail="no se puede cancelar mientras hay un cobro pendiente o confirmado",
                )
        elif _FORWARD.get(order["status"]) != target:
            raise HTTPException(status_code=409, detail="transición no permitida")
        conn.execute(
            text(
                """
                UPDATE orders
                SET status = :status, updated_at = now()
                WHERE id = :id AND business_id = :business_id
                """
            ),
            {"status": target, "id": str(order_id), "business_id": str(business_id)},
        )
    return {**_member_order(order), "status": target}


@router.get("/businesses/{business_id}/payments")
def list_payments(business_id: UUID, request: Request) -> list[dict]:
    user_id = _member(request, business_id, write=False, roles=_CASH_ROLES)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        rows = conn.execute(
            text(
                """
                SELECT id::text AS id, order_id::text AS order_id, status, amount_centavos,
                       currency, provider, created_at, updated_at
                FROM payment_attempts
                WHERE business_id = :business_id
                ORDER BY created_at DESC, id DESC
                """
            ),
            {"business_id": str(business_id)},
        ).mappings().all()
    payments = []
    for row in rows:
        created_at = row["created_at"]
        updated_at = row["updated_at"]
        payments.append(
            {
                "id": row["id"],
                "order_id": row["order_id"],
                "status": row["status"],
                "amount_centavos": row["amount_centavos"],
                "currency": str(row["currency"]).strip(),
                "provider": row["provider"],
                "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
                "updated_at": updated_at.isoformat() if isinstance(updated_at, datetime) else updated_at,
            }
        )
    return payments


def _confirm_cash(conn, business_id: str, order_id: str, amount_centavos: int) -> None:
    attempt_id = str(uuid4())
    conn.execute(
        text(
            """
            INSERT INTO payment_attempts (
              id, business_id, order_id, provider, amount_centavos, currency,
              status, idempotency_key
            ) VALUES (
              :id, :business_id, :order_id, 'cash', :amount_centavos, 'MXN',
              'confirmed', :idempotency_key
            )
            """
        ),
        {
            "id": attempt_id,
            "business_id": business_id,
            "order_id": order_id,
            "amount_centavos": amount_centavos,
            "idempotency_key": attempt_id,
        },
    )
    conn.execute(
        text(
            """
            INSERT INTO payment_events (id, business_id, attempt_id, provider, dedupe_key, status)
            VALUES (:id, :business_id, :attempt_id, 'cash', :dedupe_key, 'confirmed')
            """
        ),
        {
            "id": str(uuid4()),
            "business_id": business_id,
            "attempt_id": attempt_id,
            "dedupe_key": f"cash-confirm:{attempt_id}",
        },
    )


@router.post("/businesses/{business_id}/orders/{order_id}/cash")
def cash_order(business_id: UUID, order_id: UUID, request: Request) -> dict:
    user_id = _member(request, business_id, write=True, roles=_CASH_ROLES)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        order = conn.execute(
            text(
                """
                SELECT id::text AS id, order_number, status, total_centavos,
                       customer_alias, service_ref, created_at
                FROM orders
                WHERE id = :id AND business_id = :business_id
                FOR UPDATE
                """
            ),
            {"id": str(order_id), "business_id": str(business_id)},
        ).mappings().first()
        if order is None:
            raise HTTPException(status_code=404, detail="pedido no encontrado")
        if order["status"] != "awaiting_payment":
            raise HTTPException(status_code=409, detail="el pedido no acepta un cobro")
        blocking = conn.execute(
            text(
                """
                SELECT 1
                FROM payment_attempts
                WHERE order_id = :id
                  AND business_id = :business_id
                  AND status IN ('confirmed', 'pending', 'unknown')
                LIMIT 1
                """
            ),
            {"id": str(order_id), "business_id": str(business_id)},
        ).first()
        if blocking is not None:
            raise HTTPException(status_code=409, detail="el pedido ya tiene un cobro")
        amount = int(order["total_centavos"])
        _confirm_cash(conn, str(business_id), str(order_id), amount)
        paid = conn.execute(
            text(
                """
                UPDATE orders
                SET status = 'paid', updated_at = now()
                WHERE id = :id AND business_id = :business_id AND status = 'awaiting_payment'
                """
            ),
            {"id": str(order_id), "business_id": str(business_id)},
        )
        if paid.rowcount != 1:
            raise HTTPException(status_code=409, detail="el pedido no acepta un cobro")
    return {**_member_order(order), "status": "paid"}


@router.post("/businesses/{business_id}/cash-sales", status_code=201)
def cash_sale(business_id: UUID, body: CashSaleIn, request: Request) -> dict:
    concept = body.concept.strip()
    if not concept:
        raise HTTPException(status_code=400, detail="el concepto es obligatorio")
    user_id = _member(request, business_id, write=True, roles=_CASH_ROLES)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        business = conn.execute(
            text("SELECT timezone FROM businesses WHERE id = :id"),
            {"id": str(business_id)},
        ).mappings().first()
        if business is None:
            raise HTTPException(status_code=404, detail="negocio no encontrado")
        service_date, order_number = _next_order_number(conn, str(business_id), business["timezone"])
        order_id = str(uuid4())
        conn.execute(
            text(
                """
                INSERT INTO orders (
                  id, business_id, public_token, status, total_centavos, currency,
                  idempotency_key, service_date, order_number
                ) VALUES (
                  :id, :business_id, :public_token, 'paid', :total_centavos, 'MXN',
                  :idempotency_key, :service_date, :order_number
                )
                """
            ),
            {
                "id": order_id,
                "business_id": str(business_id),
                "public_token": secrets.token_urlsafe(32),
                "total_centavos": body.amount_centavos,
                "idempotency_key": str(uuid4()),
                "service_date": service_date,
                "order_number": order_number,
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO order_lines (
                  id, order_id, business_id, product_id, name,
                  unit_price_centavos, quantity, subtotal_centavos
                ) VALUES (
                  :id, :order_id, :business_id, NULL, :name,
                  :unit_price_centavos, 1, :subtotal_centavos
                )
                """
            ),
            {
                "id": str(uuid4()),
                "order_id": order_id,
                "business_id": str(business_id),
                "name": concept,
                "unit_price_centavos": body.amount_centavos,
                "subtotal_centavos": body.amount_centavos,
            },
        )
        _confirm_cash(conn, str(business_id), order_id, body.amount_centavos)
    return {
        "id": order_id,
        "order_number": order_number,
        "status": "paid",
        "total_centavos": body.amount_centavos,
        "concept": concept,
    }
