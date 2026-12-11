"""Envío de correo con Resend.

Primero la API HTTP (POST https://api.resend.com/emails). Si la API no responde
(red, tiempo agotado, 429 o 5xx), se reintenta una vez por el SMTP de Resend con
la misma clave. Un 4xx de la API no se reintenta: el SMTP lo rechazaría igual.
"""

import logging
import os
import smtplib
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import make_msgid

import httpx

log = logging.getLogger(__name__)

# Las pruebas inyectan aquí un httpx.MockTransport. En producción es None y se usa la red real.
_transport: httpx.BaseTransport | None = None

RESEND_URL = "https://api.resend.com/emails"
SMTP_HOST = "smtp.resend.com"
SMTP_PORT = 465
SMTP_USER = "resend"
DEFAULT_NAME = "TuWebMX Menús"


def _default_smtp(host: str, port: int, timeout: float) -> smtplib.SMTP:
    return smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context())


# Las pruebas reemplazan esta fábrica por un SMTP falso.
_smtp_factory: Callable[[str, int, float], smtplib.SMTP] = _default_smtp


class MailError(Exception):
    """No se pudo entregar el correo al proveedor."""


class _ApiUnavailable(MailError):
    """La API no respondió o falló de su lado: vale la pena probar por SMTP."""


def configured() -> bool:
    return bool(os.environ.get("RESEND_API_KEY", "").strip() and os.environ.get("MAIL_FROM", "").strip())


def sender() -> str:
    raw = os.environ.get("MAIL_FROM", "").strip()
    # Una dirección sola recibe el nombre visible de la marca.
    return raw if "<" in raw else f"{DEFAULT_NAME} <{raw}>"


def send(*, to: str, subject: str, text: str, html: str) -> None:
    key = os.environ.get("RESEND_API_KEY", "").strip()
    if not key:
        raise MailError("correo no configurado")
    try:
        _send_api(key, to=to, subject=subject, text=text, html=html)
    except _ApiUnavailable as exc:
        log.warning("Resend API no disponible (%s); reintento por SMTP", exc)
        _send_smtp(key, to=to, subject=subject, text=text, html=html)


def _send_api(key: str, *, to: str, subject: str, text: str, html: str) -> None:
    body = {"from": sender(), "to": [to], "subject": subject, "text": text, "html": html}
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=4.0), transport=_transport) as client:
            response = client.post(RESEND_URL, json=body, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as exc:
        raise _ApiUnavailable(f"sin respuesta: {type(exc).__name__}") from exc
    if response.status_code == 429 or response.status_code >= 500:
        raise _ApiUnavailable(f"respondió {response.status_code}")
    if response.status_code >= 300:
        raise MailError(f"el proveedor de correo respondió {response.status_code}")


def _send_smtp(key: str, *, to: str, subject: str, text: str, html: str) -> None:
    message = EmailMessage()
    message["From"] = sender()
    message["To"] = to
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain=sender().rsplit("@", 1)[-1].rstrip(">"))
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    try:
        with _smtp_factory(SMTP_HOST, SMTP_PORT, 15.0) as smtp:
            smtp.login(SMTP_USER, key)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"tampoco salió por SMTP: {type(exc).__name__}") from exc


def login_code_message(code: str) -> dict[str, str]:
    pretty = f"{code[:4]} {code[4:]}"
    text = (
        f"Tu código para entrar a TuWebMX Menús es {pretty}.\n\n"
        "Vence en 10 minutos. Si no lo pediste, ignora este correo."
    )
    html = (
        '<div style="font-family:Arial,sans-serif;color:#0f1d44;max-width:420px">'
        '<p style="font-size:16px">Tu código para entrar a <strong>TuWebMX Menús</strong>:</p>'
        f'<p style="font-size:36px;font-weight:800;letter-spacing:6px;margin:16px 0">{pretty}</p>'
        '<p style="font-size:14px;color:#4a5675">Vence en 10 minutos. Si no lo pediste, ignora este correo.</p>'
        "</div>"
    )
    return {"subject": f"{pretty} es tu código de TuWebMX Menús", "text": text, "html": html}
