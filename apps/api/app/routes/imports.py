import json
from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.access import current_actor, membership_role, require_csrf, require_owner
from app.db import get_engine, set_context
from app.extraction import ExtractionError
from app.extraction import extract_menu as _extract_menu
from app.images import normalize_image, safe_storage_path
from app.security import upload_dir

router = APIRouter()

_MAX_IMAGES = 5
_MAX_IMAGE_BYTES = 10_000_000


class PublishProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price_centavos: int | None = Field(default=None, ge=0)


class PublishCategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    products: list[PublishProductIn] = Field(default_factory=list)


class PublishIn(BaseModel):
    categories: list[PublishCategoryIn]
    publish: bool


def extract_menu(images: list[bytes], *, transport=None) -> dict:
    """Public menu draft. Calls OpenRouter only when OPENROUTER_API_KEY is set."""
    return _extract_menu(images, transport=transport)


def _engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _as_json(value: object) -> object:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _require_prices(body: PublishIn) -> None:
    # products.price_centavos is NOT NULL, so a missing price cannot be stored.
    for category in body.categories:
        if not category.name.strip():
            raise HTTPException(status_code=400, detail="el nombre es obligatorio")
        for product in category.products:
            if not product.name.strip():
                raise HTTPException(status_code=400, detail="el nombre es obligatorio")
            if product.price_centavos is None:
                raise HTTPException(status_code=400, detail="escribe un precio")


@router.post("/businesses/{business_id}/imports", status_code=201)
async def create_import(
    business_id: UUID,
    request: Request,
    images: list[UploadFile] = File(...),
) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    if not images:
        raise HTTPException(status_code=400, detail="envía al menos una imagen")
    if len(images) > _MAX_IMAGES:
        raise HTTPException(status_code=400, detail="máximo 5 imágenes")

    cleaned_images: list[tuple[bytes, str, str]] = []
    for upload in images:
        raw = await upload.read(_MAX_IMAGE_BYTES + 1)
        if len(raw) > _MAX_IMAGE_BYTES:
            raise HTTPException(status_code=400, detail="la imagen supera 10 MB")
        try:
            cleaned_images.append(normalize_image(raw, max_bytes=_MAX_IMAGE_BYTES))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        # La lectura tarda segundos: fuera del bucle de eventos para no frenar las demás peticiones.
        draft = await run_in_threadpool(extract_menu, [cleaned for cleaned, _mime, _suffix in cleaned_images])
    except ExtractionError as exc:
        raise HTTPException(
            status_code=502, detail="no pudimos leer la foto, intenta con otra más nítida o de frente"
        ) from exc
    if not any(category["products"] for category in draft["categories"]):
        raise HTTPException(status_code=422, detail="no encontramos platillos en la foto, prueba con otra")
    import_id = str(uuid4())
    written: list[tuple[object, str, str, str, int]] = []
    try:
        for cleaned, mime, suffix in cleaned_images:
            file_id = str(uuid4())
            storage_key = f"{uuid4().hex}{suffix}"
            path = safe_storage_path(upload_dir(), str(business_id), storage_key)
            path.parent.mkdir(parents=True, exist_ok=True)
            written.append((path, file_id, storage_key, mime, len(cleaned)))
            path.write_bytes(cleaned)
        with _engine().begin() as conn:
            set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
            for _path, file_id, storage_key, mime, byte_size in written:
                conn.execute(
                    text(
                        """
                        INSERT INTO stored_files (id, business_id, storage_key, mime, byte_size, public)
                        VALUES (:id, :business_id, :storage_key, :mime, :byte_size, false)
                        """
                    ),
                    {
                        "id": file_id,
                        "business_id": str(business_id),
                        "storage_key": storage_key,
                        "mime": mime,
                        "byte_size": byte_size,
                    },
                )
            conn.execute(
                text(
                    """
                    INSERT INTO menu_imports (id, business_id, status, schema_version, result_json)
                    VALUES (:id, :business_id, 'ready', 1, CAST(:result_json AS jsonb))
                    """
                ),
                {
                    "id": import_id,
                    "business_id": str(business_id),
                    "result_json": json.dumps(draft),
                },
            )
            for _path, file_id, _storage_key, _mime, _byte_size in written:
                conn.execute(
                    text(
                        """
                        INSERT INTO menu_import_files (import_id, file_id, business_id)
                        VALUES (:import_id, :file_id, :business_id)
                        """
                    ),
                    {
                        "import_id": import_id,
                        "file_id": file_id,
                        "business_id": str(business_id),
                    },
                )
    except Exception:
        for path, _file_id, _storage_key, _mime, _byte_size in written:
            path.unlink(missing_ok=True)
        raise
    return {"id": import_id, "status": "ready", "result_json": draft}


@router.get("/businesses/{business_id}/imports/{import_id}")
def get_import(business_id: UUID, import_id: UUID, request: Request) -> dict:
    actor = current_actor(request)
    require_owner(membership_role(actor.user_id, business_id))
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        row = conn.execute(
            text(
                """
                SELECT id::text, status, result_json
                FROM menu_imports
                WHERE id = :id AND business_id = :business_id
                """
            ),
            {"id": str(import_id), "business_id": str(business_id)},
        ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="importación no encontrada")
    return {"id": row["id"], "status": row["status"], "result_json": _as_json(row["result_json"])}


@router.post("/businesses/{business_id}/imports/{import_id}/publish")
def publish_import(
    business_id: UUID, import_id: UUID, body: PublishIn, request: Request
) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    _require_prices(body)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        current = conn.execute(
            text(
                """
                SELECT status
                FROM menu_imports
                WHERE id = :id AND business_id = :business_id
                FOR UPDATE
                """
            ),
            {"id": str(import_id), "business_id": str(business_id)},
        ).mappings().first()
        if current is None:
            raise HTTPException(status_code=404, detail="importación no encontrada")
        if current["status"] == "published":
            raise HTTPException(status_code=409, detail="la importación ya fue publicada")
        if current["status"] != "ready":
            raise HTTPException(status_code=409, detail="la importación no está lista")
        for position, category in enumerate(body.categories):
            category_id = str(uuid4())
            conn.execute(
                text(
                    """
                    INSERT INTO categories (id, business_id, name, position)
                    VALUES (:id, :business_id, :name, :position)
                    """
                ),
                {
                    "id": category_id,
                    "business_id": str(business_id),
                    "name": category.name.strip(),
                    "position": position,
                },
            )
            for product_position, product in enumerate(category.products):
                conn.execute(
                    text(
                        """
                        INSERT INTO products (
                          id, business_id, category_id, name, description, price_centavos,
                          disponible, publicado, position
                        )
                        VALUES (
                          :id, :business_id, :category_id, :name, :description, :price_centavos,
                          true, :publicado, :position
                        )
                        """
                    ),
                    {
                        "id": str(uuid4()),
                        "business_id": str(business_id),
                        "category_id": category_id,
                        "name": product.name.strip(),
                        "description": product.description.strip() if product.description else None,
                        "price_centavos": product.price_centavos,
                        "publicado": body.publish,
                        "position": product_position,
                    },
                )
        updated = conn.execute(
            text(
                """
                UPDATE menu_imports
                SET status = 'published', updated_at = now()
                WHERE id = :id AND business_id = :business_id AND status = 'ready'
                """
            ),
            {"id": str(import_id), "business_id": str(business_id)},
        )
        if updated.rowcount != 1:
            raise HTTPException(status_code=409, detail="la importación ya fue publicada")
    return {"id": str(import_id), "status": "published"}
