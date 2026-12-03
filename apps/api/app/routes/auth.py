from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.access import current_actor, normalize_email, require_csrf, require_password
from app.cookies import clear_session_cookies, set_session_cookies
from app.db import get_engine
from app.security import encode_session, hash_csrf, hash_password, new_csrf_token, verify_password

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
