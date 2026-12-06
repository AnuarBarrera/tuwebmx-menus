import logging
import os
import secrets
import shutil
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text

from app.db import get_engine, set_context
from app.routes.auth import _record_attempt, _start_session
from app.security import deployment_mode, hash_password, upload_dir

router = APIRouter()

# Tope de demos nuevas por ventana de 15 minutos, para todo el servidor.
DEMO_LIMIT = 30
_RATE_KEY = "demo:global"
logger = logging.getLogger(__name__)

_MENU = [
    (
        "Tacos",
        [
            ("Taco al pastor", "Con piña, cebolla y cilantro.", 3500),
            ("Taco de bistec", "Con queso y salsa de la casa.", 4000),
            ("Gringa", "Pastor con queso en tortilla de harina.", 6500),
        ],
    ),
    (
        "Bebidas",
        [
            ("Agua de horchata", "Vaso grande.", 2500),
            ("Refresco", "Lata de 355 ml.", 2200),
        ],
    ),
    (
        "Para probar el cobro",
        [("Taco de prueba", "Cuesta un peso. Sirve para probar un cobro real.", 100)],
    ),
]


def demo_enabled() -> bool:
    return os.environ.get("DEMO_ENABLED", "false").strip().lower() == "true"


def _available() -> bool:
    return demo_enabled() and deployment_mode() == "saas"


def demo_max_age_hours() -> int:
    try:
        return max(1, int(os.environ.get("DEMO_MAX_AGE_HOURS", "24")))
    except ValueError:
        return 24


def purge_old_demos(engine) -> int:
    """Borra las demos más viejas que DEMO_MAX_AGE_HOURS, con sus datos y fotos. Nunca toca negocios reales."""
    with engine.begin() as conn:
        removed = [
            str(row[0])
            for row in conn.execute(
                text("SELECT purge_demo_businesses(make_interval(hours => :hours))"),
                {"hours": demo_max_age_hours()},
            )
        ]
    root = Path(upload_dir()).resolve()
    for business_id in removed:
        folder = (root / str(UUID(business_id))).resolve()
        if folder.parent == root:
            shutil.rmtree(folder, ignore_errors=True)
    return len(removed)


@router.get("/auth/demo")
def demo_status() -> dict:
    return {"enabled": _available()}


@router.post("/auth/demo", status_code=201)
def demo_login(response: Response) -> dict:
    # Sin DEMO_ENABLED, o en modo single, la ruta no existe.
    if not _available():
        raise HTTPException(status_code=404, detail="no encontrado")
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")

    # La limpieza no debe impedir abrir una demo nueva.
    try:
        purged = purge_old_demos(engine)
        if purged:
            logger.info("demos borradas: %s", purged)
    except Exception:
        logger.exception("no se pudieron borrar las demos viejas")

    user_id = str(uuid4())
    business_id = str(uuid4())
    suffix = secrets.token_hex(4)
    email = f"demo-{secrets.token_hex(6)}@demo.invalid"
    slug = f"demo-{suffix}"

    with engine.begin() as conn:
        recent = conn.execute(
            text(
                "SELECT count(*) FROM auth_attempts "
                "WHERE email = :key AND created_at > now() - interval '15 minutes'"
            ),
            {"key": _RATE_KEY},
        ).scalar_one()
        if recent >= DEMO_LIMIT:
            raise HTTPException(status_code=429, detail="demasiadas demos, espera unos minutos")
        _record_attempt(conn, _RATE_KEY)

        # La contraseña es aleatoria y no se entrega: esta cuenta solo entra por /auth/demo.
        conn.execute(
            text("INSERT INTO users (id, email, password_hash) VALUES (:id, :email, :hash)"),
            {"id": user_id, "email": email, "hash": hash_password(secrets.token_urlsafe(32))},
        )
        set_context(conn, business_id=business_id, user_id=user_id, access="member")
        conn.execute(
            text(
                """
                INSERT INTO businesses (id, slug, name, timezone, address, is_demo)
                VALUES (:id, :slug, 'Fonda Demo', 'America/Mexico_City', 'Calle Ejemplo 123, Ciudad de México', true)
                """
            ),
            {"id": business_id, "slug": slug},
        )
        conn.execute(
            text(
                "INSERT INTO memberships (id, user_id, business_id, role) "
                "VALUES (:id, :user_id, :business_id, 'owner')"
            ),
            {"id": str(uuid4()), "user_id": user_id, "business_id": business_id},
        )
        for weekday in range(7):
            conn.execute(
                text(
                    "INSERT INTO business_hours (id, business_id, weekday, opens_local, closes_local, position) "
                    "VALUES (:id, :business_id, :weekday, '00:00', '23:59', :position)"
                ),
                {"id": str(uuid4()), "business_id": business_id, "weekday": weekday, "position": weekday},
            )
        for category_position, (category_name, products) in enumerate(_MENU):
            category_id = str(uuid4())
            conn.execute(
                text(
                    "INSERT INTO categories (id, business_id, name, position) "
                    "VALUES (:id, :business_id, :name, :position)"
                ),
                {"id": category_id, "business_id": business_id, "name": category_name, "position": category_position},
            )
            for position, (name, description, price) in enumerate(products):
                conn.execute(
                    text(
                        """
                        INSERT INTO products (
                          id, business_id, category_id, name, description, price_centavos,
                          disponible, publicado, position
                        )
                        VALUES (:id, :business_id, :category_id, :name, :description, :price,
                                true, true, :position)
                        """
                    ),
                    {
                        "id": str(uuid4()),
                        "business_id": business_id,
                        "category_id": category_id,
                        "name": name,
                        "description": description,
                        "price": price,
                        "position": position,
                    },
                )

    csrf_token = _start_session(response, user_id)
    return {"user": {"id": user_id, "email": email}, "csrf_token": csrf_token, "slug": slug}
