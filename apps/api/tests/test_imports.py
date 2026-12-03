import io

from fastapi.testclient import TestClient
from PIL import Image

from tests.conftest import auth_headers, register

AMBIGUOUS_DRAFT = {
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


def _business(client: TestClient, payload: dict, name: str = "Tacos El Farol", slug: str | None = None) -> dict:
    body = {"name": name, "timezone": "America/Mexico_City"}
    if slug:
        body["slug"] = slug
    response = client.post("/api/v1/businesses", json=body, headers=auth_headers(payload))
    assert response.status_code == 201, response.text
    return response.json()


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="PNG")
    return buffer.getvalue()


def _import_menu(client: TestClient, payload: dict, business_id: str) -> dict:
    response = client.post(
        f"/api/v1/businesses/{business_id}/imports",
        headers=auth_headers(payload),
        files=[("images", ("menu.png", _png(), "image/png"))],
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_ambiguous_draft_has_null_price_and_publish_requires_one(client):
    owner = register(client, "importa@example.com")
    business = _business(client, owner, slug="importa")
    created = _import_menu(client, owner, business["id"])
    assert created["status"] == "ready"
    assert created["result_json"] == AMBIGUOUS_DRAFT
    assert created["result_json"]["categories"][0]["products"][0]["price_minor"] is None

    fetched = client.get(
        f"/api/v1/businesses/{business['id']}/imports/{created['id']}",
        headers=auth_headers(owner),
    )
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["id"] == created["id"]
    assert body["status"] == "ready"
    assert body["result_json"]["categories"][0]["products"][0]["price_minor"] is None

    missing_price = client.post(
        f"/api/v1/businesses/{business['id']}/imports/{created['id']}/publish",
        headers=auth_headers(owner),
        json={
            "publish": True,
            "categories": [
                {
                    "name": "Sugeridos",
                    "products": [
                        {"name": "Platillo ilegible", "description": None, "price_centavos": None}
                    ],
                }
            ],
        },
    )
    assert missing_price.status_code == 400
    assert missing_price.json()["detail"] == "escribe un precio"
    catalog = client.get(f"/api/v1/businesses/{business['id']}/catalog")
    assert catalog.status_code == 200
    assert catalog.json()["categories"] == []

    published = client.post(
        f"/api/v1/businesses/{business['id']}/imports/{created['id']}/publish",
        headers=auth_headers(owner),
        json={
            "publish": True,
            "categories": [
                {
                    "name": "Sugeridos",
                    "products": [
                        {
                            "name": "Platillo ilegible",
                            "description": "Por confirmar",
                            "price_centavos": 8500,
                        }
                    ],
                }
            ],
        },
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"

    catalog = client.get(f"/api/v1/businesses/{business['id']}/catalog")
    assert catalog.status_code == 200
    categories = catalog.json()["categories"]
    assert len(categories) == 1
    assert categories[0]["name"] == "Sugeridos"
    product = categories[0]["products"][0]
    assert product["name"] == "Platillo ilegible"
    assert product["description"] == "Por confirmar"
    assert product["price_centavos"] == 8500
    assert product["publicado"] is True

    again = client.post(
        f"/api/v1/businesses/{business['id']}/imports/{created['id']}/publish",
        headers=auth_headers(owner),
        json={
            "publish": True,
            "categories": [
                {
                    "name": "Sugeridos",
                    "products": [{"name": "Otro", "price_centavos": 1000}],
                }
            ],
        },
    )
    assert again.status_code == 409


def test_other_tenant_gets_404(client):
    owner = register(client, "duena-import@example.com")
    business = _business(client, owner, slug="duena-import")
    created = _import_menu(client, owner, business["id"])
    client.post("/api/v1/auth/logout", headers=auth_headers(owner))

    other = register(client, "otro-import@example.com")
    _business(client, other, name="Pozole Luna", slug="luna-import")
    hidden = client.get(f"/api/v1/businesses/{business['id']}/imports/{created['id']}")
    assert hidden.status_code == 404


def test_non_image_is_400(client):
    owner = register(client, "archivo@example.com")
    business = _business(client, owner, slug="archivo")
    rejected = client.post(
        f"/api/v1/businesses/{business['id']}/imports",
        headers=auth_headers(owner),
        files={"images": ("nota.txt", b"esto no es una imagen", "text/plain")},
    )
    assert rejected.status_code == 400
