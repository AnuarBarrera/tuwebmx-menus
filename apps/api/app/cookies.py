from fastapi import Response

from app.security import CSRF_COOKIE, SESSION_COOKIE, SESSION_HOURS, session_cookie_secure


def set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    secure = session_cookie_secure()
    max_age = SESSION_HOURS * 60 * 60
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
