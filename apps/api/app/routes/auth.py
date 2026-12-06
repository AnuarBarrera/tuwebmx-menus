import hashlib
import hmac
import secrets
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import mailer
from app.access import current_actor, normalize_email, require_csrf, require_password
from app.cookies import clear_session_cookies, set_session_cookies
from app.db import get_engine
from app.security import (
    encode_session,
    hash_csrf,
    hash_password,
    jwt_secret,
    new_csrf_token,
    verify_password,
)

router = APIRouter()
_LOGIN_ERROR = "correo o contraseña incorrectos"


class Credentials(BaseModel):
    email: str
    password: str


def _open():
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="base de datos no disponible")
    return engine


def _too_many_attempts(conn, email: str) -> bool:
    count = conn.execute(
        text(
            """
            SELECT count(*) FROM auth_attempts
            WHERE email = :email AND created_at > now() - interval '15 minutes'
            """
        ),
        {"email": email},
    ).scalar_one()
    return count >= 10


def _record_attempt(conn, email: str) -> None:
    conn.execute(
        text("INSERT INTO auth_attempts (id, email) VALUES (:id, :email)"),
        {"id": str(uuid4()), "email": email},
    )


def _start_session(response: Response, user_id: str) -> str:
    session_id = str(uuid4())
    csrf_token = new_csrf_token()
    with _open().begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO sessions (id, user_id, expires_at, csrf_token_hash)
                VALUES (:id, :user_id, now() + interval '12 hours', :csrf_hash)
                """
            ),
            {
                "id": session_id,
                "user_id": user_id,
                "csrf_hash": hash_csrf(csrf_token),
            },
        )
    set_session_cookies(response, encode_session(user_id, session_id), csrf_token)
    return csrf_token


CODE_TTL_MINUTES = 10
CODE_MAX_ATTEMPTS = 5
CODES_PER_EMAIL = 5  # cada 15 minutos
CODES_GLOBAL_PER_HOUR = 300


class CodeRequest(BaseModel):
    email: str


class CodeVerify(BaseModel):
    email: str
    code: str


def _code_hash(email: str, code: str) -> str:
    return hmac.new(jwt_secret().encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


@router.post("/auth/code", status_code=202)
def request_code(body: CodeRequest) -> dict:
    email = normalize_email(body.email)
    if not mailer.configured():
        raise HTTPException(status_code=503, detail="el envío de códigos no está disponible")
    code = f"{secrets.randbelow(10**8):08d}"
    code_id = str(uuid4())
    with _open().begin() as conn:
        recent = conn.execute(
            text(
                """
                SELECT count(*) FILTER (WHERE email = :email AND created_at > now() - interval '15 minutes'),
                       count(*)
                FROM login_codes WHERE created_at > now() - interval '1 hour'
                """
            ),
            {"email": email},
        ).one()
        if recent[0] >= CODES_PER_EMAIL or recent[1] >= CODES_GLOBAL_PER_HOUR:
            raise HTTPException(status_code=429, detail="pediste muchos códigos, espera unos minutos")
        # Solo vale el último código pedido.
        conn.execute(
            text("UPDATE login_codes SET consumed_at = now() WHERE email = :email AND consumed_at IS NULL"),
            {"email": email},
        )
        conn.execute(
            text(
                """
                INSERT INTO login_codes (id, email, code_hash, expires_at)
                VALUES (:id, :email, :hash, now() + make_interval(mins => :ttl))
                """
            ),
            {"id": code_id, "email": email, "hash": _code_hash(email, code), "ttl": CODE_TTL_MINUTES},
        )
    try:
        mailer.send(to=email, **mailer.login_code_message(code))
    except mailer.MailError as exc:
        with _open().begin() as conn:
            conn.execute(text("UPDATE login_codes SET consumed_at = now() WHERE id = :id"), {"id": code_id})
        raise HTTPException(status_code=502, detail="no pudimos enviar el correo, intenta de nuevo") from exc
    return {"sent": True, "expires_in_minutes": CODE_TTL_MINUTES}


@router.post("/auth/code/verify")
def verify_code(body: CodeVerify, response: Response) -> dict:
    email = normalize_email(body.email)
    code = "".join(ch for ch in body.code if ch.isdigit())
    if len(code) != 8:
        raise HTTPException(status_code=400, detail="el código tiene 8 dígitos")
    with _open().begin() as conn:
        row = conn.execute(
            text(
                """
                SELECT id::text AS id, code_hash, attempts, expires_at > now() AS alive
                FROM login_codes
                WHERE email = :email AND consumed_at IS NULL
                ORDER BY created_at DESC LIMIT 1
                FOR UPDATE
                """
            ),
            {"email": email},
        ).mappings().first()
        if row is None or not row["alive"]:
            failure = (400, "el código venció, pide uno nuevo")
        elif row["attempts"] >= CODE_MAX_ATTEMPTS:
            conn.execute(text("UPDATE login_codes SET consumed_at = now() WHERE id = :id"), {"id": row["id"]})
            failure = (429, "demasiados intentos, pide un código nuevo")
        elif not hmac.compare_digest(row["code_hash"], _code_hash(email, code)):
            conn.execute(text("UPDATE login_codes SET attempts = attempts + 1 WHERE id = :id"), {"id": row["id"]})
            failure = (400, "el código no coincide")
        else:
            failure = None
            conn.execute(text("UPDATE login_codes SET consumed_at = now() WHERE id = :id"), {"id": row["id"]})
            user = conn.execute(
                text("SELECT id::text AS id, status FROM users WHERE email = :email"), {"email": email}
            ).mappings().first()
            created = user is None
            if created:
                user_id = str(uuid4())
                # Sin contraseña utilizable: esta cuenta entra solo con código.
                conn.execute(
                    text("INSERT INTO users (id, email, password_hash) VALUES (:id, :email, :hash)"),
                    {"id": user_id, "email": email, "hash": hash_password(secrets.token_urlsafe(32))},
                )
            elif user["status"] != "active":
                failure = (403, "esta cuenta está desactivada")
            else:
                user_id = user["id"]
    if failure is not None:
        raise HTTPException(status_code=failure[0], detail=failure[1])
    csrf_token = _start_session(response, user_id)
    return {"user": {"id": user_id, "email": email}, "csrf_token": csrf_token, "new_user": created}


@router.post("/auth/register", status_code=201)
def register(body: Credentials, response: Response) -> dict:
    email = normalize_email(body.email)
    password = require_password(body.password)
    user_id = str(uuid4())
    try:
        with _open().begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO users (id, email, password_hash)
                    VALUES (:id, :email, :password_hash)
                    """
                ),
                {"id": user_id, "email": email, "password_hash": hash_password(password)},
            )
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="ese correo ya está registrado") from exc
    csrf_token = _start_session(response, user_id)
    return {"user": {"id": user_id, "email": email}, "csrf_token": csrf_token}


@router.post("/auth/login")
def login(body: Credentials, response: Response) -> dict:
    email = normalize_email(body.email)
    with _open().begin() as conn:
        if _too_many_attempts(conn, email):
            blocked = True
            user_id = None
        else:
            blocked = False
            row = conn.execute(
                text(
                    """
                    SELECT id::text AS id, password_hash
                    FROM users
                    WHERE email = :email AND status = 'active'
                    """
                ),
                {"email": email},
            ).mappings().first()
            if row is None or not verify_password(row["password_hash"], body.password):
                _record_attempt(conn, email)
                user_id = None
            else:
                user_id = row["id"]
    if blocked:
        raise HTTPException(status_code=429, detail="demasiados intentos, espera unos minutos")
    if user_id is None:
        raise HTTPException(status_code=401, detail=_LOGIN_ERROR)
    csrf_token = _start_session(response, user_id)
    return {"user": {"id": user_id, "email": email}, "csrf_token": csrf_token}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    actor = current_actor(request)
    require_csrf(request, actor)
    with _open().begin() as conn:
        conn.execute(
            text("UPDATE sessions SET revoked_at = now() WHERE id = :sid AND revoked_at IS NULL"),
            {"sid": actor.session_id},
        )
    clear_session_cookies(response)


@router.get("/me")
def me(request: Request) -> dict:
    actor = current_actor(request)
    with _open().connect() as conn:
        memberships = conn.execute(
            text(
                """
                SELECT business_id::text AS business_id, role, slug, name
                FROM memberships_for_user(:user_id)
                ORDER BY name
                """
            ),
            {"user_id": actor.user_id},
        ).mappings().all()
    return {
        "user": {"id": actor.user_id, "email": actor.email},
        "memberships": [dict(row) for row in memberships],
    }
