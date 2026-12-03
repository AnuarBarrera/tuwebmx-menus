# TuWebMX Menús

Demo de hackathon para que un restaurante publique su carta, reciba pedidos y vea sus entradas de dinero. El comensal no crea cuenta. El cobro digital usa una notificación push de CoDi a través de Pey. Sin clave de Pey, el pago se simula y queda rotulado como simulación.

La spec del producto está en `SPEC-TuWebMX-Menus-v0.3.md`. La nota sobre facturación está en `docs/nota-fiscal.md`. El aviso de privacidad usa `contacto@tuwebmx.com`.

Licencia Apache 2.0.

## Qué incluye

- Carta pública en `/m/{slug}`, con precios, horario y disponibilidad.
- Número de orden del día. Al marcarla entregada, el comensal deja de verla.
- Roles: propietario, caja y cocina.
- Caja registra ventas en efectivo y descarga un Excel de las ventas.
- Cocina avanza el pedido: preparación, listo y entregado.
- Importación de fotos a un borrador. Sin clave de OpenRouter no se llama a ningún modelo y el precio ilegible queda vacío hasta que el propietario lo corrige.
- CLABE del restaurante. Sin clave de Pey se guarda localmente y no se registra en Banxico.

Quedan fuera las notificaciones con el navegador cerrado, el reparto, el inventario y el timbrado de facturas.

## Arranque

Requiere Docker.

```bash
cp .env.example .env
docker compose up -d --build
docker compose run --rm api alembic upgrade head
```

Abre http://localhost:8080. PostgreSQL no se publica al host.

Cambia `POSTGRES_PASSWORD` y `JWT_SECRET` antes de un despliegue que no sea local. Los valores `change-me` del ejemplo no son secretos, y tampoco deben usarse fuera de esta máquina.

## Variables

| Variable | Uso |
|---|---|
| `PEY_API_KEY` | Vacía en el demo. Con una clave autorizada, el cobro puede enviar el push CoDi. |
| `PEY_WEBHOOK_SECRET` | Firma de los webhooks de Pey. Vacío hasta tener una clave. |
| `OPENROUTER_API_KEY` | Vacía. Sin ella, la foto no sale del servidor. |
| `OPENROUTER_MODEL` | Por defecto `google/gemma-4-31b-it:free`. El modelo de pago validado es `google/gemini-3.8-flash`. |

El celular de quien paga son 10 dígitos y solo se usa para enviar el push. No crea una cuenta.

## Pruebas

```bash
docker compose run --rm --no-deps \
  -v "$PWD/apps/api:/app" \
  -e DATABASE_URL=postgresql+psycopg://menus_app:change-me@db:5432/menus_b3 \
  -e MIGRATION_DATABASE_URL=postgresql+psycopg://menus:change-me@db:5432/menus_b3 \
  -e APP_DB_PASSWORD=change-me \
  -e JWT_SECRET=test-secret-value-with-32-bytes-min \
  -e UPLOAD_DIR=/tmp/menu-uploads \
  -e DEPLOYMENT_MODE=saas \
  -e PEY_API_KEY= \
  -e OPENROUTER_API_KEY= \
  -w /app api pytest tests/test_orders.py tests/test_cierre.py tests/test_imports.py tests/test_extraction.py -q
```

Esas pruebas no llaman a Pey ni a OpenRouter.
