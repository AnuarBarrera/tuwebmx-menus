import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jwt
from fastapi import HTTPException, Request
from sqlalchemy import text

from app.db import get_engine
from app.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    csrf_matches,
    decode_session,
)

_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAPS = re.compile(r"^https?://\S+$")


@dataclass(frozen=True)
class Actor:
    user_id: str
    email: str
    session_id: str
    csrf_hash: str


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if not _EMAIL.fullmatch(email) or len(email) > 254:
        raise HTTPException(status_code=400, detail="correo inválido")
    return email


def require_password(value: str) -> str:
    if len(value) < 10 or len(value) > 200:
        raise HTTPException(status_code=400, detail="la contraseña necesita al menos 10 caracteres")
    return value


def normalize_slug(value: str) -> str:
    slug = value.strip().lower()
    if not _SLUG.fullmatch(slug) or not 3 <= len(slug) <= 48:
        raise HTTPException(status_code=400, detail="el slug solo admite minúsculas, números y guiones")
    return slug


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    slug = slug[:48].strip("-")
    return slug if len(slug) >= 3 else "negocio"


def require_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(status_code=400, detail="zona horaria desconocida") from exc
    return value


def normalize_maps_url(value: str | None) -> str | None:
    if value is None or value.strip() == "":
        return None
    url = value.strip()
    if not _MAPS.fullmatch(url) or len(url) > 500:
        raise HTTPException(status_code=400, detail="el enlace de Maps debe ser http o https")
    return url


def current_actor(request: Request) -> Actor:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="sesión requerida")
    try:
        payload = decode_session(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="sesión inválida") from exc
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT u.id::text AS user_id, u.email, s.id::text AS session_id, s.csrf_token_hash
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.id = :sid
                  AND u.id = :uid
                  AND s.revoked_at IS NULL
                  AND s.expires_at > now()
                  AND u.status = 'active'
                """
            ),
            {"sid": payload["sid"], "uid": payload["sub"]},
        ).mappings().first()
    if row is None:
        raise HTTPException(status_code=401, detail="sesión inválida")
    return Actor(
        user_id=row["user_id"],
        email=row["email"],
        session_id=row["session_id"],
        csrf_hash=row["csrf_token_hash"],
    )


def require_csrf(request: Request, actor: Actor) -> None:
    header = request.headers.get("x-csrf-token", "")
    cookie = request.cookies.get(CSRF_COOKIE, "")
    if not header or header != cookie or not csrf_matches(header, actor.csrf_hash):
        raise HTTPException(status_code=403, detail="token CSRF inválido")


def membership_role(user_id: str, business_id: UUID) -> str:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT business_id::text AS business_id, role FROM memberships_for_user(:user_id)"),
            {"user_id": user_id},
        ).mappings()
        for row in rows:
            if row["business_id"] == str(business_id):
                return row["role"]
    raise HTTPException(status_code=404, detail="negocio no encontrado")


def require_owner(role: str) -> None:
    if role != "owner":
        raise HTTPException(status_code=403, detail="solo el propietario puede hacer este cambio")
