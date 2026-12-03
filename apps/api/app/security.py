import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

SESSION_HOURS = 12
SESSION_COOKIE = "menus_session"
CSRF_COOKIE = "menus_csrf"
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def hash_csrf(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_matches(token: str, token_hash: str) -> bool:
    return secrets.compare_digest(hash_csrf(token), token_hash)


def jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET is not set")
    return secret


def jwt_issuer() -> str:
    return os.environ.get("JWT_ISSUER", "tuwebmx-menus")


def jwt_audience() -> str:
    return os.environ.get("JWT_AUDIENCE", "tuwebmx-menus")


def session_cookie_secure() -> bool:
    return os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"


def deployment_mode() -> str:
    return os.environ.get("DEPLOYMENT_MODE", "saas")


def upload_dir() -> str:
    return os.environ.get("UPLOAD_DIR", "/data/uploads")


def encode_session(user_id: str, session_id: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": user_id,
            "sid": session_id,
            "iss": jwt_issuer(),
            "aud": jwt_audience(),
            "iat": now,
            "exp": now + timedelta(hours=SESSION_HOURS),
        },
        jwt_secret(),
        algorithm="HS256",
    )


def decode_session(token: str) -> dict:
    return jwt.decode(
        token,
        jwt_secret(),
        algorithms=["HS256"],
        audience=jwt_audience(),
        issuer=jwt_issuer(),
        options={"require": ["exp", "iss", "aud", "sub", "sid"]},
    )
