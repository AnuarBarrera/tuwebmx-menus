from datetime import UTC, datetime, time
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import text

from app import pey
from app.db import get_engine, set_context
from app.hours import Interval, is_open
from app.images import safe_storage_path
from app.routes.orders import demo_charge_centavos
from app.security import upload_dir

router = APIRouter()


def _engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _clock(value: str) -> time:
    return time.fromisoformat(value)


@router.get("/public/menus/{slug}")
def public_menu(slug: str) -> dict:
    with _engine().begin() as conn:
        business_id = conn.execute(
            text("SELECT resolve_public_business(:slug)"),
            {"slug": slug},
        ).scalar()
        if business_id is None:
            raise HTTPException(status_code=404, detail="menú no encontrado")
        set_context(conn, business_id=str(business_id), user_id=None, access="public")
        business = conn.execute(
            text(
                """
                SELECT name, slug, timezone, address, maps_url, is_manually_closed,
                       logo_file_id::text AS logo_file_id
                FROM businesses
                WHERE id = :id
                """
            ),
            {"id": str(business_id)},
        ).mappings().first()
        if business is None:
            raise HTTPException(status_code=404, detail="menú no encontrado")
        hours = conn.execute(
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
        categories = conn.execute(
            text(
                """
                SELECT id::text, name, position
                FROM categories
                WHERE business_id = :id
                ORDER BY position, name
                """
            ),
            {"id": str(business_id)},
        ).mappings().all()
        products = conn.execute(
            text(
                """
                SELECT id::text, category_id::text AS category_id, name, description,
                       price_centavos, disponible, image_file_id::text AS image_file_id, position
                FROM products
                WHERE business_id = :id
                ORDER BY position, name
                """
            ),
            {"id": str(business_id)},
        ).mappings().all()
        # Misma regla que el cobro: sin cuenta CoDi activa, un negocio real no puede cobrar con Pey.
        set_context(conn, business_id=str(business_id), user_id=None, access="member")
        is_demo = conn.execute(
            text("SELECT is_demo FROM businesses WHERE id = :id"), {"id": str(business_id)}
        ).scalar_one()
        active_account = conn.execute(
            text(
                """
                SELECT EXISTS (
                  SELECT 1 FROM payout_accounts
                  WHERE business_id = :id AND codi_status = 'active' AND pey_account_id IS NOT NULL
                )
                """
            ),
            {"id": str(business_id)},
        ).scalar_one()
    accepts_codi = (not pey.configured()) or bool(is_demo) or bool(active_account)
    grouped: dict[str, list[dict]] = {row["id"]: [] for row in categories}
    for product in products:
        grouped.setdefault(product["category_id"], []).append(
            {
                "id": product["id"],
                "name": product["name"],
                "description": product["description"],
                "price_centavos": product["price_centavos"],
                "disponible": product["disponible"],
                "image_url": (
                    f"/api/v1/public/files/{product['image_file_id']}"
                    if product["image_file_id"]
                    else None
                ),
            }
        )
    intervals = [
        Interval(row["weekday"], _clock(row["opens"]), _clock(row["closes"])) for row in hours
    ]
    return {
        "name": business["name"],
        "slug": business["slug"],
        "timezone": business["timezone"],
        "address": business["address"],
        "maps_url": business["maps_url"],
        "logo_url": (
            f"/api/v1/public/files/{business['logo_file_id']}" if business["logo_file_id"] else None
        ),
        "is_manually_closed": business["is_manually_closed"],
        "accepts_codi": accepts_codi,
        "is_demo": bool(is_demo),
        "demo_charge_centavos": demo_charge_centavos() if is_demo else None,
        "is_open": is_open(
            intervals,
            manually_closed=business["is_manually_closed"],
            timezone=business["timezone"],
            now=datetime.now(UTC),
        ),
        "hours": [dict(row) for row in hours],
        "categories": [
            {"id": row["id"], "name": row["name"], "products": grouped.get(row["id"], [])}
            for row in categories
        ],
    }


@router.get("/public/files/{file_id}")
def public_file(file_id: UUID) -> FileResponse:
    with _engine().connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT storage_key, mime, business_id::text AS business_id
                FROM public_file_for_download(:id)
                """
            ),
            {"id": str(file_id)},
        ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="archivo no encontrado")
    try:
        path = safe_storage_path(upload_dir(), row["business_id"], row["storage_key"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="archivo no encontrado") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="archivo no encontrado")
    return FileResponse(path, media_type=row["mime"])
