"""Envío de correo con Resend (POST https://api.resend.com/emails)."""

import os

import httpx

# Las pruebas inyectan aquí un httpx.MockTransport. En producción es None y se usa la red real.
_transport: httpx.BaseTransport | None = None

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_NAME = "TuWebMX Menús"


class MailError(Exception):
    """No se pudo entregar el correo al proveedor."""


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
    body = {"from": sender(), "to": [to], "subject": subject, "text": text, "html": html}
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), transport=_transport) as client:
            response = client.post(RESEND_URL, json=body, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as exc:
        raise MailError("sin respuesta del proveedor de correo") from exc
    if response.status_code >= 300:
        raise MailError(f"el proveedor de correo respondió {response.status_code}")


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
