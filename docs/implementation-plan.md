# Plan de implementación — TuWebMX Menús

## Objetivo

Permitir que un negocio de comida transforme su menú físico en un canal digital de pedidos y cobros bancarios sin contratar desarrollo a medida. Validar que un comercio puede publicar un menú desde fotografías, recibir un pedido y verificar un pago Pey/CoDi de extremo a extremo.

## Arquitectura

Monolito modular. Dominios previstos: `accounts`, `businesses`, `catalog`, `menu_imports`, `orders`, `payments`, `notifications`, `reporting`. La lógica comercial, la persistencia y los adaptadores externos se separan sin capas vacías. React consume FastAPI. OpenAPI y Pydantic son la fuente de los contratos HTTP. El backend es la autoridad de importes, pedidos, pagos y permisos.

Tres servicios Docker Compose, y solo esos: `web` (Nginx sirve el React compilado y hace proxy de `/api/` hacia `api:8000`), `api` (FastAPI/Uvicorn) y `db` (PostgreSQL 16). Volúmenes persistentes para la base y para las imágenes subidas. La base no se publica al host. Las migraciones son un comando explícito, no un paso automático de arranque.

## Stack

- Python 3.13
- FastAPI 0.165.0
- Pydantic 2.14.4
- SQLAlchemy 2.0.58
- Alembic 1.20.1
- PostgreSQL 16
- React/Vite
- Node 22
- Nginx
- Docker Compose con servicios `web`, `api`, `db`

## Spec

`/home/anuarbarrera/hackatonNacional/SPEC-TuWebMX-Menus-v0.3.md`

## Restricciones globales

El código vive en la raíz del repositorio, no dentro de un directorio anidado `tuwebmx-menus/`. No hay Redis, Celery ni Kubernetes.

Sesiones: Argon2id, una fila `sessions`, JWT de vida corta en cookie HttpOnly que transporta el id de sesión, `Secure` en HTTPS, `SameSite=Lax`, token CSRF en mutaciones. Validar firma, algoritmo, expiración, issuer `tuwebmx-menus` y audience `tuwebmx-menus`. Membership es la autoridad de permisos. Sin OAuth, MFA ni recuperación por correo en P0.

Roles: `owner` administra el negocio. `operator` atiende pedidos y cambia disponibilidad. El comprador anónimo usa rutas públicas. El administrador de plataforma no lee secretos ni pedidos de otros tenants. `DEPLOYMENT_MODE=single` rechaza un segundo negocio cuando ya existe el primero. `saas` permite muchos negocios.

RLS: rol de runtime `menus_app`, sin superusuario y sin `BYPASSRLS`. El rol de migración `menus_migrator` es dueño de las tablas. El contexto de tenant es `SET LOCAL` dentro de la transacción. El menú público y el checkout resuelven el negocio por slug o token opaco. El `business_id` aportado por el cliente se ignora. Las políticas y los roles RLS son trabajo de B1; B0 solo registra la decisión. La migración baseline no crea tablas.

Pey, verificado en docs.pey.mx el 2026-12-02:

- Una API key de instalación, creada en portal.pey.mx. Ningún endpoint público crea API keys.
- Un webhook por API key. Las firmas usan Standard Webhooks. `webhook-id` deduplica.
- `POST /bank-account` registra una CLABE bajo esa key. Obligatorios: `alias`, `name`, `clabe` (18 dígitos), `entity` (`BUSINESS` o `PERSON`). Opcional: `taxId`. La respuesta es `id` y `codiStatus`.
- Estados: `PENDING`, `PROCESSING`, `ACTIVE`, `ERROR`. Solo `ACTIVE` puede recibir pagos. Banxico puede tardar hasta 5 días hábiles. El webhook `bank.account.updated` se dispara solo en la transición a `ACTIVE`. `GET /bank-account/:id` es como se leen los demás estados. `ERROR` expone `errorMessage` en ese GET.
- `POST /codi/qr` envía `bankAccountId` para que el depósito caiga en la CLABE del negocio. Omitirlo deposita en la cuenta ligada a la key de la plataforma. Los montos en la frontera Pey son pesos MXN. Dentro del sistema, el dinero son centavos enteros. `amount: 0` y `expiration: 0` están prohibidos en nuestro adaptador.
- Un QR puede pagarse más de una vez hasta que expira. Cada pago tiene su propio `transactionId`. No hay `Idempotency-Key` documentado en `POST /codi/qr`. Nuestra base de datos guarda la clave de idempotencia. Una llamada incierta pasa a `unknown` y no crea un segundo QR.
- `GET /transaction/:id` lee una transacción liquidada. Un QR no es una transacción. La página `https://docs.pey.mx/docs/api/get-co-di-qr-transactions/` existe y debe releerse antes de programar el adaptador. No inventar sus parámetros.
- Solo producción: `https://api.pey.mx`. El sandbox está anunciado como próximo. Las llamadas reales mueven dinero real y siguen bloqueadas hasta que exista una key autorizada. Las pruebas usan `FakePaymentProvider`.
- Push CoDi (`POST /codi/pn`) es P1.

Dinero: centavos enteros, nunca float. Los totales del pedido se calculan en el servidor. `Idempotency-Key` en la creación pública del pedido, única en la base de datos por negocio.

El polling del tablero de pedidos cada 4 segundos es P0. SSE queda fuera de B0 y no es requisito de P0.

## Layout de B0

El andamiaje vive en la raíz `/home/anuarbarrera/hackatonNacional`. B0 no crea paquetes de dominio ni `app/infrastructure/`.

```text
AGENTS.md
README.md
SPEC-TuWebMX-Menus-v0.3.md
docker-compose.yml
.env.example
.gitignore
apps/api/pyproject.toml
apps/api/requirements.lock          # o uv.lock
apps/api/Dockerfile
apps/api/app/__init__.py
apps/api/app/main.py
apps/api/app/db.py
apps/api/alembic.ini
apps/api/alembic/env.py
apps/api/alembic/versions/<rev>_baseline.py
apps/api/tests/test_health.py
apps/web/package.json
apps/web/package-lock.json
apps/web/tsconfig.json
apps/web/vite.config.ts
apps/web/index.html
apps/web/src/main.tsx
apps/web/src/App.tsx
apps/web/nginx.conf
apps/web/Dockerfile
docs/implementation-plan.md
docs/traceability.md
docs/progress.md
docs/adr/0001-stack-y-layout.md
docs/adr/0002-sesiones.md
docs/adr/0003-rls.md
docs/adr/0004-frontera-pey.md
docs/adr/0005-dinero-e-idempotencia.md
```

`apps/api` expone `GET /api/v1/health` y `GET /api/v1/ready`. La revisión baseline de Alembic deja `upgrade()` y `downgrade()` vacíos: no crea tablas. `apps/web` es un cascarón de estado en español (México), construido con Node 22 y servido por Nginx. `docker-compose.yml` declara `db`, `api` y `web`. El servicio `web` publica `8080:80`. PostgreSQL no publica puerto en el host.

## B1

B1 no ha empezado. Auth, tenants, catálogo, horarios, menú público, políticas RLS, roles de base de datos y sus pruebas quedan fuera de este andamiaje.
