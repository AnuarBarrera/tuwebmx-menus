import json
import re
import smtplib

import httpx
import pytest

import app.mailer as mailer


class FakeSMTP:
    """Hace de smtp.resend.com: guarda lo que llega o falla si se le pide."""

    def __init__(self, inbox: "Inbox"):
        self.inbox = inbox

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        assert (user, password) == ("resend", "re_test")

    def send_message(self, message):
        if self.inbox.smtp_fails:
            raise smtplib.SMTPServerDisconnected("caído")
        text = message.get_body(preferencelist=("plain",)).get_content()
        self.inbox.messages.append(
            {"via": "smtp", "from": message["From"], "to": [message["To"]], "text": text}
        )


class Inbox:
    def __init__(self):
        self.messages: list[dict] = []
        self.status = 200
        self.network_down = False
        self.smtp_fails = False
        self.smtp_calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == mailer.RESEND_URL
        assert request.headers["authorization"] == "Bearer re_test"
        if self.network_down:
            raise httpx.ConnectError("Network is unreachable", request=request)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "falla"})
        self.messages.append({"via": "api", **json.loads(request.content)})
        return httpx.Response(200, json={"id": "email_1"})

    def smtp(self, host, port, timeout):
        assert (host, port) == ("smtp.resend.com", 465)
        self.smtp_calls += 1
        return FakeSMTP(self)

    def last_code(self) -> str:
        text = self.messages[-1]["text"]
        match = re.search(r"(\d{4}) (\d{4})", text)
        assert match, text
        return match.group(1) + match.group(2)


@pytest.fixture
def inbox(monkeypatch) -> Inbox:
    box = Inbox()
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("MAIL_FROM", "no-reply@menus.example.com")
    monkeypatch.setattr(mailer, "_transport", httpx.MockTransport(box))
    monkeypatch.setattr(mailer, "_smtp_factory", box.smtp)
    return box


def _ask(client, email="ana@example.com"):
    return client.post("/api/v1/auth/code", json={"email": email})


def _verify(client, code, email="ana@example.com"):
    return client.post("/api/v1/auth/code/verify", json={"email": email, "code": code})


def test_code_creates_the_account_and_opens_a_session(client, inbox):
    assert _ask(client, " Ana@Example.com ").status_code == 202
    [message] = inbox.messages
    assert message["to"] == ["ana@example.com"]
    assert message["from"] == "TuWebMX Menús <no-reply@menus.example.com>"
    code = inbox.last_code()
    assert len(code) == 8

    response = _verify(client, f"{code[:4]} {code[4:]}")
    assert response.status_code == 200, response.text
    assert response.json()["new_user"] is True
    assert client.get("/api/v1/me").json()["user"]["email"] == "ana@example.com"

    # El código ya se usó.
    assert _verify(client, code).status_code == 400

    # La segunda vez entra a la misma cuenta.
    _ask(client)
    again = _verify(client, inbox.last_code())
    assert again.status_code == 200
    assert again.json()["new_user"] is False
    assert again.json()["user"]["id"] == response.json()["user"]["id"]


def test_only_the_latest_code_works(client, inbox):
    _ask(client)
    first = inbox.last_code()
    _ask(client)
    second = inbox.last_code()
    if first != second:
        assert _verify(client, first).status_code == 400
    assert _verify(client, second).status_code == 200


def test_five_wrong_tries_burn_the_code(client, inbox):
    _ask(client)
    good = inbox.last_code()
    wrong = "00000000" if good != "00000000" else "11111111"
    for _ in range(5):
        assert _verify(client, wrong).status_code == 400
    assert _verify(client, good).status_code == 429
    assert _verify(client, good).status_code == 400


def test_code_requests_are_rate_limited(client, inbox):
    for _ in range(5):
        assert _ask(client).status_code == 202
    assert _ask(client).status_code == 429
    assert _ask(client, "otra@example.com").status_code == 202


def test_mail_failure_returns_502_and_the_code_is_void(client, inbox):
    inbox.status = 500
    inbox.smtp_fails = True
    assert _ask(client).status_code == 502
    assert inbox.smtp_calls == 1
    assert _verify(client, "12345678").status_code == 400


@pytest.mark.parametrize("failure", ["network", 500, 429])
def test_smtp_backs_up_the_api_when_it_does_not_answer(client, inbox, failure):
    if failure == "network":
        inbox.network_down = True
    else:
        inbox.status = failure
    assert _ask(client).status_code == 202
    [message] = inbox.messages
    assert message["via"] == "smtp"
    assert message["to"] == ["ana@example.com"]
    assert message["from"] == "TuWebMX Menús <no-reply@menus.example.com>"
    assert _verify(client, inbox.last_code()).status_code == 200


def test_api_rejection_is_not_retried_by_smtp(client, inbox):
    inbox.status = 422
    assert _ask(client).status_code == 502
    assert inbox.smtp_calls == 0


def test_without_mail_config_the_endpoint_says_so(client):
    assert _ask(client).status_code == 503


def test_malformed_input_is_rejected(client, inbox):
    assert _ask(client, "no-es-correo").status_code == 400
    assert _verify(client, "1234").status_code == 400
