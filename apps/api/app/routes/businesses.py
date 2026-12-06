import re
from datetime import UTC, datetime, time
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import pey
from app.access import (
    current_actor,
    membership_role,
    normalize_email,
    normalize_maps_url,
    normalize_slug,
    require_csrf,
    require_owner,
    require_password,
    require_timezone,
    slugify,
)
from app.db import get_engine, set_context
from app.hours import Interval, is_open
from app.security import deployment_mode, hash_password

router = APIRouter()


class BusinessIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = None
    timezone: str = "America/Mexico_City"
    address: str | None = Field(default=None, max_length=300)
    maps_url: str | None = None


class BusinessPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = None
    address: str | None = Field(default=None, max_length=300)
    maps_url: str | None = None
    is_manually_closed: bool | None = None
    logo_file_id: UUID | None = None


class OperatorIn(BaseModel):
    email: str
    password: str


class StaffIn(BaseModel):
    email: str
    password: str
    role: Literal["caja", "cocina"]


class PayoutAccountIn(BaseModel):
    alias: str = Field(min_length=1, max_length=120)
    legal_name: str = Field(min_length=1, max_length=200)
    clabe: str
    entity: Literal["BUSINESS", "PERSON"]
    tax_id: str | None = Field(default=None, max_length=20)


_CLABE = re.compile(r"^[0-9]{18}$")


class HourIn(BaseModel):
    weekday: int = Field(ge=0, le=6)
    opens: str
    closes: str


class HoursIn(BaseModel):
    intervals: list[HourIn]


def _engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _parse_time(value: str) -> time:
    try:
        parsed = time.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="la hora usa el formato HH:MM") from exc
    if parsed.second or parsed.microsecond:
        raise HTTPException(status_code=400, detail="la hora usa el formato HH:MM")
    return parsed


def _business_row(conn, business_id: UUID) -> dict:
    row = conn.execute(
        text(
            """
            SELECT id::text, slug, name, timezone, currency, status, address, maps_url,
                   is_manually_closed, logo_file_id::text AS logo_file_id, is_demo
            FROM businesses
            WHERE id = :id
            """
        ),
        {"id": str(business_id)},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="negocio no encontrado")
    return dict(row)


@router.post("/businesses", status_code=201)
def create_business(body: BusinessIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    timezone = require_timezone(body.timezone)
    address = body.address.strip() if body.address else None
    maps_url = normalize_maps_url(body.maps_url)
    explicit_slug = normalize_slug(body.slug) if body.slug else None
    base_slug = explicit_slug or slugify(body.name)
    business_id = str(uuid4())
    with _engine().begin() as conn:
        if deployment_mode() == "single":
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('tuwebmx-single-business')::bigint)"))
            if conn.execute(text("SELECT business_count()")).scalar_one() >= 1:
                raise HTTPException(status_code=409, detail="este servidor ya tiene su negocio")
        set_context(conn, business_id=business_id, user_id=actor.user_id, access="member")
        slug = base_slug
        inserted = False
        attempts = 1 if explicit_slug else 6
        for offset in range(attempts):
            candidate = base_slug if offset == 0 else f"{base_slug}-{offset + 1}"
            if len(candidate) > 48:
                candidate = candidate[:48].strip("-")
            try:
                with conn.begin_nested():
                    conn.execute(
                        text(
                            """
                            INSERT INTO businesses (id, slug, name, timezone, address, maps_url)
                            VALUES (:id, :slug, :name, :timezone, :address, :maps_url)
                            """
                        ),
                        {
                            "id": business_id,
                            "slug": candidate,
                            "name": body.name.strip(),
                            "timezone": timezone,
                            "address": address or None,
                            "maps_url": maps_url,
                        },
                    )
                slug = candidate
                inserted = True
                break
            except IntegrityError:
                continue
        if not inserted:
            raise HTTPException(status_code=409, detail="ese slug ya está usado")
        conn.execute(
            text(
                """
                INSERT INTO memberships (id, user_id, business_id, role)
                VALUES (:id, :user_id, :business_id, 'owner')
                """
            ),
            {"id": str(uuid4()), "user_id": actor.user_id, "business_id": business_id},
        )
    return {"id": business_id, "slug": slug, "name": body.name.strip(), "role": "owner"}


@router.get("/businesses/{business_id}")
def get_business(business_id: UUID, request: Request) -> dict:
    actor = current_actor(request)
    role = membership_role(actor.user_id, business_id)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        row = _business_row(conn, business_id)
    row["role"] = role
    return row


@router.patch("/businesses/{business_id}")
def patch_business(business_id: UUID, body: BusinessPatch, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    changes: dict[str, object] = {}
    if "name" in body.model_fields_set and body.name is not None:
        changes["name"] = body.name.strip()
    if "timezone" in body.model_fields_set and body.timezone is not None:
        changes["timezone"] = require_timezone(body.timezone)
    if "address" in body.model_fields_set:
        changes["address"] = body.address.strip() if body.address else None
    if "maps_url" in body.model_fields_set:
        changes["maps_url"] = normalize_maps_url(body.maps_url)
    if "is_manually_closed" in body.model_fields_set:
        changes["is_manually_closed"] = body.is_manually_closed
    if "logo_file_id" in body.model_fields_set:
        changes["logo_file_id"] = str(body.logo_file_id) if body.logo_file_id else None
    if not changes:
        raise HTTPException(status_code=400, detail="no hay cambios")
    assignments = ", ".join(f"{column} = :{column}" for column in changes)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        if "logo_file_id" in changes and changes["logo_file_id"] is not None:
            found = conn.execute(
                text("SELECT 1 FROM stored_files WHERE id = :id AND business_id = :business_id"),
                {"id": changes["logo_file_id"], "business_id": str(business_id)},
            ).first()
            if found is None:
                raise HTTPException(status_code=404, detail="archivo no encontrado")
            conn.execute(
                text("UPDATE stored_files SET public = true WHERE id = :id"),
                {"id": changes["logo_file_id"]},
            )
        conn.execute(
            text(f"UPDATE businesses SET {assignments}, updated_at = now() WHERE id = :id"),
            {**changes, "id": str(business_id)},
        )
        row = _business_row(conn, business_id)
    row["role"] = "owner"
    return row


def _add_staff(business_id: UUID, actor_user_id: str, email: str, password: str, role: str) -> dict:
    with _engine().begin() as conn:
        existing = conn.execute(
            text("SELECT id::text AS id FROM users WHERE email = :email"),
            {"email": email},
        ).mappings().first()
        if existing is None:
            password = require_password(password)
            user_id = str(uuid4())
            conn.execute(
                text("INSERT INTO users (id, email, password_hash) VALUES (:id, :email, :password_hash)"),
                {"id": user_id, "email": email, "password_hash": hash_password(password)},
            )
        else:
            user_id = existing["id"]
        set_context(conn, business_id=str(business_id), user_id=actor_user_id, access="member")
        try:
            conn.execute(
                text(
                    """
                    INSERT INTO memberships (id, user_id, business_id, role)
                    VALUES (:id, :user_id, :business_id, :role)
                    """
                ),
                {"id": str(uuid4()), "user_id": user_id, "business_id": str(business_id), "role": role},
            )
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="esa persona ya pertenece al negocio") from exc
    return {"user_id": user_id, "email": email, "role": role}


@router.post("/businesses/{business_id}/operators", status_code=201)
def create_operator(business_id: UUID, body: OperatorIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    email = normalize_email(body.email)
    return _add_staff(business_id, actor.user_id, email, body.password, "cocina")


@router.post("/businesses/{business_id}/staff", status_code=201)
def create_staff(business_id: UUID, body: StaffIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    if body.role not in {"caja", "cocina"}:
        raise HTTPException(status_code=400, detail="el rol debe ser caja o cocina")
    email = normalize_email(body.email)
    return _add_staff(business_id, actor.user_id, email, body.password, body.role)


def clabe_is_valid(clabe: str) -> bool:
    """CLABE de 18 dígitos con dígito verificador correcto (pesos 3, 7, 1)."""
    if _CLABE.fullmatch(clabe) is None:
        return False
    weights = (3, 7, 1) * 6
    total = sum((int(digit) * weights[index]) % 10 for index, digit in enumerate(clabe[:17]))
    return (10 - total % 10) % 10 == int(clabe[17])


def _payout_out(row, *, is_demo: bool) -> dict:
    return {
        "alias": row["alias"],
        "legal_name": row["legal_name"],
        "clabe_last4": row["clabe"][-4:],
        "entity": row["entity"],
        "tax_id": row["tax_id"],
        "registered": row["pey_account_id"] is not None,
        "codi_status": row["codi_status"],
        "error": row["pey_error"],
        "can_charge": row["codi_status"] == "active" and row["pey_account_id"] is not None,
        "is_demo": is_demo,
    }


_PAYOUT_COLUMNS = "alias, legal_name, clabe, entity, tax_id, pey_account_id, codi_status, pey_error"


def _read_payout(business_id: UUID, user_id: str):
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        is_demo = conn.execute(
            text("SELECT is_demo FROM businesses WHERE id = :id"), {"id": str(business_id)}
        ).scalar_one()
        row = conn.execute(
            text(
                f"""
                SELECT {_PAYOUT_COLUMNS},
                       checked_at IS NULL OR checked_at < now() - interval '60 seconds' AS stale
                FROM payout_accounts WHERE business_id = :id
                """
            ),
            {"id": str(business_id)},
        ).mappings().first()
    return row, bool(is_demo)


@router.get("/businesses/{business_id}/payout-account")
def get_payout_account(business_id: UUID, request: Request) -> dict:
    actor = current_actor(request)
    require_owner(membership_role(actor.user_id, business_id))
    row, is_demo = _read_payout(business_id, actor.user_id)
    if row is None:
        return {"account": None, "is_demo": is_demo}
    waiting = row["codi_status"] in ("pending", "processing") and row["pey_account_id"]
    if waiting and row["stale"] and pey.configured():
        # Consulta a Pey fuera de la transacción; si no responde, se muestra lo último conocido.
        try:
            fresh = pey.get_bank_account(row["pey_account_id"])
        except pey.PeyError:
            fresh = None
        with _engine().begin() as conn:
            set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
            if fresh is not None:
                conn.execute(
                    text(
                        """
                        UPDATE payout_accounts SET codi_status = :status, pey_error = :error,
                          checked_at = now(), updated_at = now()
                        WHERE business_id = :id AND pey_account_id = :pey_id
                        """
                    ),
                    {
                        "status": fresh["codi_status"],
                        "error": fresh["error"],
                        "id": str(business_id),
                        "pey_id": row["pey_account_id"],
                    },
                )
            else:
                conn.execute(
                    text("UPDATE payout_accounts SET checked_at = now() WHERE business_id = :id"),
                    {"id": str(business_id)},
                )
        row, is_demo = _read_payout(business_id, actor.user_id)
    return {"account": _payout_out(row, is_demo=is_demo), "is_demo": is_demo}


@router.put("/businesses/{business_id}/payout-account")
def put_payout_account(business_id: UUID, body: PayoutAccountIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    alias = body.alias.strip()
    legal_name = body.legal_name.strip()
    clabe = body.clabe.strip()
    if not alias or not legal_name:
        raise HTTPException(status_code=400, detail="faltan datos de la cuenta")
    if not clabe_is_valid(clabe):
        raise HTTPException(status_code=400, detail="revisa la CLABE: deben ser 18 dígitos y el último no coincide")
    tax_id = body.tax_id.strip().upper() if body.tax_id and body.tax_id.strip() else None
    if tax_id is not None and len(tax_id) != (12 if body.entity == "BUSINESS" else 13):
        raise HTTPException(
            status_code=400, detail="el RFC tiene 12 caracteres para persona moral y 13 para persona física"
        )
    existing, is_demo = _read_payout(business_id, actor.user_id)
    pey_account_id = None
    codi_status = "stored"
    pey_error = None
    keep = (
        existing is not None
        and existing["clabe"] == clabe
        and existing["pey_account_id"] is not None
        and existing["codi_status"] != "error"
    )
    if keep:
        # Pey no permite editar una cuenta: la misma CLABE conserva su alta.
        pey_account_id = existing["pey_account_id"]
        codi_status = existing["codi_status"]
    elif pey.configured() and not is_demo:
        # La demo nunca da de alta cuentas reales a nombre de la API key.
        try:
            result = pey.register_bank_account(
                alias=alias, name=legal_name, clabe=clabe, entity=body.entity, tax_id=tax_id
            )
        except pey.PeyRejected as exc:
            raise HTTPException(status_code=400, detail=f"Pey rechazó la cuenta: {exc}") from exc
        except pey.PeyUncertain as exc:
            raise HTTPException(
                status_code=502, detail="no pudimos confirmar el alta con Pey, intenta en un momento"
            ) from exc
        pey_account_id = result["id"]
        codi_status = result["codi_status"]
        pey_error = result["error"]
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        row = conn.execute(
            text(
                f"""
                INSERT INTO payout_accounts (
                  id, business_id, alias, legal_name, clabe, entity, tax_id, pey_account_id, codi_status,
                  pey_error, checked_at
                ) VALUES (
                  :id, :business_id, :alias, :legal_name, :clabe, :entity, :tax_id, :pey_account_id,
                  :codi_status, :pey_error, now()
                )
                ON CONFLICT (business_id) DO UPDATE SET
                  alias = EXCLUDED.alias,
                  legal_name = EXCLUDED.legal_name,
                  clabe = EXCLUDED.clabe,
                  entity = EXCLUDED.entity,
                  tax_id = EXCLUDED.tax_id,
                  pey_account_id = EXCLUDED.pey_account_id,
                  codi_status = EXCLUDED.codi_status,
                  pey_error = EXCLUDED.pey_error,
                  checked_at = now(),
                  updated_at = now()
                RETURNING {_PAYOUT_COLUMNS}
                """
            ),
            {
                "id": str(uuid4()),
                "business_id": str(business_id),
                "alias": alias,
                "legal_name": legal_name,
                "clabe": clabe,
                "entity": body.entity,
                "tax_id": tax_id,
                "pey_account_id": pey_account_id,
                "codi_status": codi_status,
                "pey_error": pey_error,
            },
        ).mappings().one()
    return {"account": _payout_out(row, is_demo=is_demo), "is_demo": is_demo}


@router.get("/businesses/{business_id}/hours")
def get_hours(business_id: UUID, request: Request) -> dict:
    actor = current_actor(request)
    membership_role(actor.user_id, business_id)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        business = _business_row(conn, business_id)
        rows = conn.execute(
            text(
                """
                SELECT weekday, to_char(opens_local, 'HH24:MI') AS opens,
                       to_char(closes_local, 'HH24:MI') AS closes
                FROM business_hours
                WHERE business_id = :id
                ORDER BY weekday, position
                """
            ),
            {"id": str(business_id)},
        ).mappings().all()
    intervals = [
        Interval(row["weekday"], _parse_time(row["opens"]), _parse_time(row["closes"])) for row in rows
    ]
    return {
        "intervals": [dict(row) for row in rows],
        "is_manually_closed": business["is_manually_closed"],
        "is_open": is_open(
            intervals,
            manually_closed=business["is_manually_closed"],
            timezone=business["timezone"],
            now=datetime.now(UTC),
        ),
    }


@router.put("/businesses/{business_id}/hours")
def put_hours(business_id: UUID, body: HoursIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    parsed = [(_item.weekday, _parse_time(_item.opens), _parse_time(_item.closes)) for _item in body.intervals]
    for _weekday, opens, closes in parsed:
        if opens == closes:
            raise HTTPException(status_code=400, detail="un intervalo no puede abrir y cerrar a la misma hora")
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        conn.execute(
            text("DELETE FROM business_hours WHERE business_id = :id"),
            {"id": str(business_id)},
        )
        for position, (weekday, opens, closes) in enumerate(parsed):
            conn.execute(
                text(
                    """
                    INSERT INTO business_hours (id, business_id, weekday, opens_local, closes_local, position)
                    VALUES (:id, :business_id, :weekday, :opens, :closes, :position)
                    """
                ),
                {
                    "id": str(uuid4()),
                    "business_id": str(business_id),
                    "weekday": weekday,
                    "opens": opens,
                    "closes": closes,
                    "position": position,
                },
            )
    return get_hours(business_id, request)
