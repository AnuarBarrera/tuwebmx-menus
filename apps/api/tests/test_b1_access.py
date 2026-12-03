import io
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from tests.conftest import auth_headers, register


def _business(client: TestClient, payload: dict, name: str = "Tacos El Farol", slug: str | None = None) -> dict:
    body = {"name": name, "timezone": "America/Mexico_City"}
    if slug:
        body["slug"] = slug
    response = client.post("/api/v1/businesses", json=body, headers=auth_headers(payload))
    assert response.status_code == 201, response.text
    return response.json()


def test_register_login_logout_and_rejected_tokens(client):
    created = register(client, "duena@example.com")
    me = client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "duena@example.com"

    client.post("/api/v1/auth/logout", headers=auth_headers(created))
    assert client.get("/api/v1/me").status_code == 401

    logged = client.post(
        "/api/v1/auth/login",
        json={"email": "duena@example.com", "password": "clave-segura-1"},
    )
    assert logged.status_code == 200
    forged = client.post(
        "/api/v1/businesses",
        json={"name": "Sin token"},
        headers={"X-CSRF-Token": "otro-token"},
    )
    assert forged.status_code == 403
    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "duena@example.com", "password": "clave-incorrecta"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "correo o contraseña incorrectos"


def test_tenants_stay_isolated_and_operator_cannot_change_price(client):
    owner_a = register(client, "a@example.com")
    business_a = _business(client, owner_a, slug="farol")
    category = client.post(
        f"/api/v1/businesses/{business_a['id']}/categories",
        json={"name": "Tacos"},
        headers=auth_headers(owner_a),
    )
    assert category.status_code == 201
    product = client.post(
        f"/api/v1/businesses/{business_a['id']}/products",
        json={
            "category_id": category.json()["id"],
            "name": "Pastor",
            "price_centavos": 3500,
            "publicado": True,
        },
        headers=auth_headers(owner_a),
    )
    assert product.status_code == 201, product.text
    hidden = client.post(
        f"/api/v1/businesses/{business_a['id']}/products",
        json={
            "category_id": category.json()["id"],
            "name": "Borrador",
            "price_centavos": 100,
            "publicado": False,
        },
        headers=auth_headers(owner_a),
    )
    assert hidden.status_code == 201

    operator = client.post(
        f"/api/v1/businesses/{business_a['id']}/operators",
        json={"email": "turno@example.com", "password": "clave-segura-2"},
        headers=auth_headers(owner_a),
    )
    assert operator.status_code == 201, operator.text
    client.post("/api/v1/auth/logout", headers=auth_headers(owner_a))
    operator_login = client.post(
        "/api/v1/auth/login",
        json={"email": "turno@example.com", "password": "clave-segura-2"},
    )
    assert operator_login.status_code == 200
    operator_payload = operator_login.json()
    forbidden = client.patch(
        f"/api/v1/businesses/{business_a['id']}/products/{product.json()['id']}",
        json={"price_centavos": 1},
        headers=auth_headers(operator_payload),
    )
    assert forbidden.status_code == 403
    available = client.patch(
        f"/api/v1/businesses/{business_a['id']}/products/{product.json()['id']}",
        json={"disponible": False},
        headers=auth_headers(operator_payload),
    )
    assert available.status_code == 200
    assert available.json()["disponible"] is False
    assert available.json()["price_centavos"] == 3500

    client.post("/api/v1/auth/logout", headers=auth_headers(operator_payload))
    owner_b = register(client, "b@example.com")
    _business(client, owner_b, name="Pozole Luna", slug="luna")
    leaked = client.get(f"/api/v1/businesses/{business_a['id']}")
    assert leaked.status_code == 404

    menu = client.get("/api/v1/public/menus/farol")
    assert menu.status_code == 200
    body = menu.json()
    names = [item["name"] for item in body["categories"][0]["products"]]
    assert names == ["Pastor"]
    assert body["categories"][0]["products"][0]["disponible"] is False
    assert "password" not in menu.text


def test_single_tenant_rejects_a_second_business(client, monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_MODE", "single")
    first = register(client, "primero@example.com")
    assert _business(client, first, slug="unico")["slug"] == "unico"
    second = register(client, "segundo@example.com")
    rejected = client.post(
        "/api/v1/businesses",
        json={"name": "Otro"},
        headers=auth_headers(second),
    )
    assert rejected.status_code == 409


def test_parallel_single_tenant_creates_one_business(database, monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_MODE", "single")

    def open_one(email: str) -> int:
        with TestClient(app) as http:
            registered = http.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "clave-segura-1"},
            )
            token = registered.json()["csrf_token"]
            created = http.post(
                "/api/v1/businesses",
                json={"name": email, "slug": email.split("@")[0]},
                headers={"X-CSRF-Token": token},
            )
            return created.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(open_one, ("uno@example.com", "dos@example.com")))
    assert sorted(codes) == [201, 409]


def test_upload_rejects_non_images_and_serves_a_real_one(client, tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    owner = register(client, "foto@example.com")
    business = _business(client, owner, slug="foto")
    text_file = client.post(
        f"/api/v1/businesses/{business['id']}/files",
        headers=auth_headers(owner),
        files={"upload": ("nota.txt", b"hola", "text/plain")},
    )
    assert text_file.status_code == 400
    image = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(image, format="PNG")
    stored = client.post(
        f"/api/v1/businesses/{business['id']}/files",
        headers=auth_headers(owner),
        files={"upload": ("foto.png", image.getvalue(), "image/png")},
    )
    assert stored.status_code == 201, stored.text
    private = client.get(f"/api/v1/public/files/{stored.json()['id']}")
    assert private.status_code == 404
    attached = client.patch(
        f"/api/v1/businesses/{business['id']}",
        json={"logo_file_id": stored.json()["id"]},
        headers=auth_headers(owner),
    )
    assert attached.status_code == 200
    public = client.get(f"/api/v1/public/files/{stored.json()['id']}")
    assert public.status_code == 200
    assert public.headers["content-type"].startswith("image/png")
