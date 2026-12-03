from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.access import current_actor, membership_role, require_csrf, require_owner
from app.db import get_engine, set_context
from app.images import normalize_image, safe_storage_path
from app.security import upload_dir

router = APIRouter()


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    position: int = 0


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    position: int | None = None


class ProductIn(BaseModel):
    category_id: UUID
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price_centavos: int = Field(ge=0)
    disponible: bool = True
    publicado: bool = False
    position: int = 0


class ProductPatch(BaseModel):
    category_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price_centavos: int | None = Field(default=None, ge=0)
    disponible: bool | None = None
    publicado: bool | None = None
    position: int | None = None
    image_file_id: UUID | None = None


def _engine():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _catalog(conn, business_id: UUID) -> dict:
    categories = conn.execute(
        text(
            """
            SELECT id::text, name, position
            FROM categories
            WHERE business_id = :business_id
            ORDER BY position, name
            """
        ),
        {"business_id": str(business_id)},
    ).mappings().all()
    products = conn.execute(
        text(
            """
            SELECT id::text, category_id::text AS category_id, name, description,
                   price_centavos, disponible, publicado, position,
                   image_file_id::text AS image_file_id
            FROM products
            WHERE business_id = :business_id
            ORDER BY position, name
            """
        ),
        {"business_id": str(business_id)},
    ).mappings().all()
    grouped: dict[str, list[dict]] = {row["id"]: [] for row in categories}
    for product in products:
        grouped.setdefault(product["category_id"], []).append(dict(product))
    return {
        "categories": [{**dict(row), "products": grouped.get(row["id"], [])} for row in categories],
    }


@router.get("/businesses/{business_id}/catalog")
def get_catalog(business_id: UUID, request: Request) -> dict:
    actor = current_actor(request)
    membership_role(actor.user_id, business_id)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        return _catalog(conn, business_id)


@router.post("/businesses/{business_id}/categories", status_code=201)
def create_category(business_id: UUID, body: CategoryIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    category_id = str(uuid4())
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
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
                "name": body.name.strip(),
                "position": body.position,
            },
        )
    return {"id": category_id, "name": body.name.strip(), "position": body.position}


@router.patch("/businesses/{business_id}/categories/{category_id}")
def patch_category(
    business_id: UUID, category_id: UUID, body: CategoryPatch, request: Request
) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    changes = {}
    if "name" in body.model_fields_set and body.name is not None:
        changes["name"] = body.name.strip()
    if "position" in body.model_fields_set and body.position is not None:
        changes["position"] = body.position
    if not changes:
        raise HTTPException(status_code=400, detail="no hay cambios")
    assignments = ", ".join(f"{column} = :{column}" for column in changes)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        result = conn.execute(
            text(
                f"UPDATE categories SET {assignments} WHERE id = :id AND business_id = :business_id"
            ),
            {**changes, "id": str(category_id), "business_id": str(business_id)},
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="categoría no encontrada")
    return {"id": str(category_id), **changes}


@router.delete("/businesses/{business_id}/categories/{category_id}", status_code=204)
def delete_category(business_id: UUID, category_id: UUID, request: Request) -> None:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        try:
            result = conn.execute(
                text("DELETE FROM categories WHERE id = :id AND business_id = :business_id"),
                {"id": str(category_id), "business_id": str(business_id)},
            )
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="la categoría todavía tiene productos") from exc
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="categoría no encontrada")


@router.post("/businesses/{business_id}/products", status_code=201)
def create_product(business_id: UUID, body: ProductIn, request: Request) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    product_id = str(uuid4())
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        category = conn.execute(
            text("SELECT 1 FROM categories WHERE id = :id AND business_id = :business_id"),
            {"id": str(body.category_id), "business_id": str(business_id)},
        ).first()
        if category is None:
            raise HTTPException(status_code=404, detail="categoría no encontrada")
        conn.execute(
            text(
                """
                INSERT INTO products (
                  id, business_id, category_id, name, description, price_centavos,
                  disponible, publicado, position
                )
                VALUES (
                  :id, :business_id, :category_id, :name, :description, :price_centavos,
                  :disponible, :publicado, :position
                )
                """
            ),
            {
                "id": product_id,
                "business_id": str(business_id),
                "category_id": str(body.category_id),
                "name": body.name.strip(),
                "description": body.description.strip() if body.description else None,
                "price_centavos": body.price_centavos,
                "disponible": body.disponible,
                "publicado": body.publicado,
                "position": body.position,
            },
        )
    return {"id": product_id}


@router.patch("/businesses/{business_id}/products/{product_id}")
def patch_product(
    business_id: UUID, product_id: UUID, body: ProductPatch, request: Request
) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    role = membership_role(actor.user_id, business_id)
    sent = body.model_fields_set
    if not sent:
        raise HTTPException(status_code=400, detail="no hay cambios")
    if role == "cocina" and not sent <= {"disponible"}:
        raise HTTPException(status_code=403, detail="cocina solo puede cambiar la disponibilidad")
    if role not in {"owner", "cocina"}:
        raise HTTPException(status_code=403, detail="sin permiso")
    changes: dict[str, object] = {}
    for field in sent:
        value = getattr(body, field)
        if value is None and field not in {"image_file_id", "description"}:
            continue
        if field in {"category_id", "image_file_id"} and value is not None:
            changes[field] = str(value)
        elif field in {"name", "description"} and isinstance(value, str):
            changes[field] = value.strip() or None
        else:
            changes[field] = value
    if not changes:
        raise HTTPException(status_code=400, detail="no hay cambios")
    assignments = ", ".join(f"{column} = :{column}" for column in changes)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        if "category_id" in changes:
            found = conn.execute(
                text("SELECT 1 FROM categories WHERE id = :id AND business_id = :business_id"),
                {"id": changes["category_id"], "business_id": str(business_id)},
            ).first()
            if found is None:
                raise HTTPException(status_code=404, detail="categoría no encontrada")
        if changes.get("image_file_id"):
            found = conn.execute(
                text("SELECT 1 FROM stored_files WHERE id = :id AND business_id = :business_id"),
                {"id": changes["image_file_id"], "business_id": str(business_id)},
            ).first()
            if found is None:
                raise HTTPException(status_code=404, detail="archivo no encontrado")
        result = conn.execute(
            text(
                f"""
                UPDATE products
                SET {assignments}, updated_at = now()
                WHERE id = :id AND business_id = :business_id
                """
            ),
            {**changes, "id": str(product_id), "business_id": str(business_id)},
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="producto no encontrado")
        if "publicado" in changes or "image_file_id" in changes:
            conn.execute(
                text(
                    """
                    UPDATE stored_files
                    SET public = EXISTS (
                      SELECT 1 FROM products
                      WHERE products.image_file_id = stored_files.id
                        AND products.publicado IS TRUE
                    )
                    WHERE business_id = :business_id
                      AND id IN (
                        SELECT image_file_id FROM products
                        WHERE id = :product_id AND image_file_id IS NOT NULL
                      )
                    """
                ),
                {"business_id": str(business_id), "product_id": str(product_id)},
            )
        row = conn.execute(
            text(
                """
                SELECT id::text, disponible, publicado, price_centavos, name
                FROM products WHERE id = :id
                """
            ),
            {"id": str(product_id)},
        ).mappings().one()
    return dict(row)


@router.delete("/businesses/{business_id}/products/{product_id}", status_code=204)
def delete_product(business_id: UUID, product_id: UUID, request: Request) -> None:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        result = conn.execute(
            text("DELETE FROM products WHERE id = :id AND business_id = :business_id"),
            {"id": str(product_id), "business_id": str(business_id)},
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="producto no encontrado")


@router.post("/businesses/{business_id}/files", status_code=201)
async def upload_file(
    business_id: UUID, request: Request, upload: UploadFile = File(...)
) -> dict:
    actor = current_actor(request)
    require_csrf(request, actor)
    require_owner(membership_role(actor.user_id, business_id))
    raw = await upload.read(5_000_001)
    try:
        cleaned, mime, suffix = normalize_image(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    file_id = str(uuid4())
    storage_key = f"{uuid4().hex}{suffix}"
    path = safe_storage_path(upload_dir(), str(business_id), storage_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cleaned)
    try:
        with _engine().begin() as conn:
            set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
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
                    "byte_size": len(cleaned),
                },
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"id": file_id, "mime": mime}


@router.get("/businesses/{business_id}/files/{file_id}")
def download_member_file(business_id: UUID, file_id: UUID, request: Request) -> FileResponse:
    actor = current_actor(request)
    membership_role(actor.user_id, business_id)
    with _engine().begin() as conn:
        set_context(conn, business_id=str(business_id), user_id=actor.user_id, access="member")
        row = conn.execute(
            text(
                """
                SELECT storage_key, mime
                FROM stored_files
                WHERE id = :id AND business_id = :business_id
                """
            ),
            {"id": str(file_id), "business_id": str(business_id)},
        ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="archivo no encontrado")
    try:
        path = safe_storage_path(upload_dir(), str(business_id), row["storage_key"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="archivo no encontrado") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="archivo no encontrado")
    return FileResponse(path, media_type=row["mime"])
