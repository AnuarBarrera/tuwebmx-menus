import csv
import io
from datetime import date
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from openpyxl import Workbook
from sqlalchemy import text

from app.access import current_actor, membership_role
from app.db import get_engine, set_context

router = APIRouter()


def _engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _member(request: Request, business_id: UUID, *, roles: set[str] | None = None) -> str:
    actor = current_actor(request)
    role = membership_role(actor.user_id, business_id)
    if role not in (roles or {"owner", "caja", "cocina"}):
        raise HTTPException(status_code=403, detail="sin permiso")
    return actor.user_id


def _civil_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="fecha inválida") from exc
    if parsed.isoformat() != value:
        raise HTTPException(status_code=400, detail="fecha inválida")
    return parsed


@router.get("/businesses/{business_id}/reports/daily")
def daily_report(business_id: UUID, request: Request, date: str) -> dict:
    day = _civil_date(date)
    user_id = _member(request, business_id, roles={"owner", "caja"})
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        business = conn.execute(
            text("SELECT timezone FROM businesses WHERE id = :id"),
            {"id": str(business_id)},
        ).mappings().first()
        if business is None:
            raise HTTPException(status_code=404, detail="negocio no encontrado")
        timezone = business["timezone"]
        totals = conn.execute(
            text(
                """
                SELECT COALESCE(SUM(amount_centavos), 0)::int AS confirmed_centavos,
                       COUNT(*)::int AS confirmed_count
                FROM payment_attempts
                WHERE business_id = :business_id
                  AND status = 'confirmed'
                  AND (updated_at AT TIME ZONE :timezone)::date = CAST(:day AS date)
                """
            ),
            {
                "business_id": str(business_id),
                "timezone": timezone,
                "day": day.isoformat(),
            },
        ).one()
        confirmed_centavos = int(totals.confirmed_centavos)
        confirmed_count = int(totals.confirmed_count)
    return {
        "date": day.isoformat(),
        "timezone": timezone,
        "confirmed_centavos": confirmed_centavos,
        "count": confirmed_count,
    }


@router.get("/businesses/{business_id}/reports/payments.csv")
def payments_csv(business_id: UUID, request: Request) -> Response:
    user_id = _member(request, business_id, roles={"owner", "caja"})
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        rows = conn.execute(
            text(
                """
                SELECT id::text AS id, order_id::text AS order_id, status,
                       amount_centavos, currency, provider
                FROM payment_attempts
                WHERE business_id = :business_id
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"business_id": str(business_id)},
        ).mappings().all()
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["id", "order_id", "status", "amount_centavos", "currency", "provider"])
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["order_id"],
                row["status"],
                row["amount_centavos"],
                str(row["currency"]).strip(),
                row["provider"],
            ]
        )
    return Response(content=buffer.getvalue(), media_type="text/csv")


@router.get("/businesses/{business_id}/reports/sales.xlsx")
def sales_xlsx(business_id: UUID, request: Request) -> Response:
    user_id = _member(request, business_id, roles={"owner", "caja"})
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=user_id, access="member")
        rows = conn.execute(
            text(
                """
                SELECT service_date AS fecha,
                       order_number AS numero_orden,
                       CASE
                         WHEN EXISTS (
                           SELECT 1
                           FROM payment_attempts
                           WHERE payment_attempts.order_id = orders.id
                             AND payment_attempts.business_id = orders.business_id
                             AND payment_attempts.provider = 'cash'
                             AND payment_attempts.status = 'confirmed'
                         ) THEN 'efectivo'
                         ELSE 'digital'
                       END AS tipo,
                       status AS estado,
                       total_centavos
                FROM orders
                WHERE business_id = :business_id
                ORDER BY service_date ASC, order_number ASC, id ASC
                """
            ),
            {"business_id": str(business_id)},
        ).mappings().all()
    book = Workbook()
    sheet = book.active
    sheet.append(["fecha", "numero_orden", "tipo", "estado", "total_centavos"])
    for row in rows:
        fecha = row["fecha"]
        sheet.append(
            [
                fecha.isoformat() if isinstance(fecha, date) else fecha,
                row["numero_orden"],
                row["tipo"],
                row["estado"],
                row["total_centavos"],
            ]
        )
    buffer = io.BytesIO()
    book.save(buffer)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="sales.xlsx"'},
    )
