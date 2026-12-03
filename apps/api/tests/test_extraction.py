import json

import pytest

from app.routes.imports import extract_menu

FIXED_DRAFT = {
    "categories": [
        {
            "name": "Sugeridos",
            "products": [
                {
                    "name": "Platillo ilegible",
                    "description": None,
                    "price_minor": None,
                    "currency": "MXN",
                    "warnings": ["precio ilegible"],
                }
            ],
        }
    ]
}

PNG = b"\x89PNG\r\n\x1a\n" + b"not-a-real-body"


def _completion(content: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def _menu_json(**product: object) -> str:
    body = {
        "name": "Taco",
        "description": "De pastor",
        "price_minor": 3500,
        "currency": "MXN",
        "warnings": [],
    }
    body.update(product)
    return json.dumps(
        {"categories": [{"name": "Tacos", "products": [body]}]},
        ensure_ascii=False,
    )


def test_empty_key_returns_the_fixed_draft_and_does_not_call_transport(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "   ")

    def transport(url, headers, payload):
        raise AssertionError(url)

    assert extract_menu([PNG], transport=transport) == FIXED_DRAFT


def test_missing_key_returns_the_fixed_draft(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert extract_menu([PNG]) == FIXED_DRAFT


def test_openrouter_request_sends_bearer_model_and_data_url(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    seen: dict = {}

    def transport(url, headers, payload):
        seen["url"] = url
        seen["headers"] = headers
        seen["payload"] = payload
        return _completion(_menu_json())

    draft = extract_menu([PNG], transport=transport)
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["payload"]["model"] == "google/gemma-4-31b-it:free"
    content = seen["payload"]["messages"][0]["content"]
    prompt = content[0]["text"]
    assert "JSON" in prompt
    for word in ("categories", "products", "name", "description", "price_minor", "MXN", "warnings"):
        assert word in prompt
    image = content[1]["image_url"]["url"]
    assert image.startswith("data:image/png;base64,")
    product = draft["categories"][0]["products"][0]
    assert product["name"] == "Taco"
    assert product["price_minor"] == 3500
    assert product["currency"] == "MXN"
    assert product["warnings"] == []


def test_model_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemini-3.8-flash")
    seen: dict = {}

    def transport(url, headers, payload):
        seen["model"] = payload["model"]
        return _completion(_menu_json())

    extract_menu([PNG], transport=transport)
    assert seen["model"] == "google/gemini-3.8-flash"


@pytest.mark.parametrize("price", [12.5, "8500", True, -1, "doce"])
def test_non_integer_price_is_null_and_warned(monkeypatch, price):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    def transport(url, headers, payload):
        return _completion(_menu_json(price_minor=price, warnings=["revisar"]))

    product = extract_menu([PNG], transport=transport)["categories"][0]["products"][0]
    assert product["name"] == "Taco"
    assert product["price_minor"] is None
    assert "precio ilegible" in product["warnings"]
    assert "revisar" in product["warnings"]


def test_null_price_stays_null_without_an_extra_warning(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    def transport(url, headers, payload):
        return _completion(_menu_json(price_minor=None, warnings=[]))

    product = extract_menu([PNG], transport=transport)["categories"][0]["products"][0]
    assert product["price_minor"] is None
    assert product["warnings"] == []


def test_prose_sets_null_price_and_a_warning(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    def transport(url, headers, payload):
        return _completion("El menú parece tener tacos, pero no puedo leer el precio.")

    assert extract_menu([PNG], transport=transport) == FIXED_DRAFT


def test_fenced_json_is_accepted(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    fenced = "```json\n" + _menu_json() + "\n```"

    def transport(url, headers, payload):
        return _completion(fenced)

    product = extract_menu([PNG], transport=transport)["categories"][0]["products"][0]
    assert product["price_minor"] == 3500


def test_non_bytes_are_rejected():
    with pytest.raises(ValueError, match="imagen válida"):
        extract_menu(["no"])
