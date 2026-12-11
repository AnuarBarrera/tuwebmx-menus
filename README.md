# TuWebMX Menús

Carta digital con pedidos y cobro CoDi real para fondas, taquerías y cafeterías de México. El negocio se registra con su correo, toma foto de la carta que ya tiene y en unos minutos está en línea con un enlace y un QR. El comensal no crea cuenta: abre la carta, pide y paga con un push de CoDi que le llega a la app de su banco, a través de [Pey](https://pey.mx).

En producción: https://menus.tuwebmx.com

Proyecto para el Hackatón México 2026. Licencia Apache 2.0. El aviso de privacidad usa `contacto@tuwebmx.com`.

## Decisiones de negocio

**CoDi en lugar de tarjeta.** Una fonda no paga comisión por cobro con tarjeta ni renta una terminal. CoDi deposita directo en la CLABE del negocio, a cualquier banco, y el comensal ya tiene la app del banco en el celular.

**Pocos datos y clics en vez de formularios.** El dueño de una fonda no va a llenar un formulario largo desde el celular. El alta pide solo el nombre del negocio; lo demás son botones:

1. **Nombre** (lo único que se escribe).
2. **Ubicación**: «Usar mi ubicación actual» o autocompletado de dirección. Se puede omitir si es solo para llevar.
3. **Horario**: presets como «Comidas» o «Por la noche», que se afinan día por día después.
4. **Carta**: foto de la carta impresa. Un modelo la lee y el dueño solo confirma los precios.
5. **Listo**: enlace, QR para imprimir y botón para compartir por WhatsApp.

Cada paso se puede saltar con «Terminar después». La CLABE se pide al final, en el panel, porque Banxico tarda en activarla y no debe frenar que la carta esté en línea.

**Sin contraseñas.** Se entra con un código de 8 dígitos que llega por correo. Nadie olvida una contraseña ni la reutiliza en otro sitio.

**Importar la carta es el camino principal.** Capturar platillo por platillo es la razón por la que un negocio abandona. Agregar a mano existe, pero como alternativa.

**Una demo que cobra de verdad, pero solo $1.** Un pago simulado no convence a nadie. En la demo, cualquier pedido, sume lo que sume, se cobra con un CoDi real de $1.00, y al confirmarse ese peso el pedido entero queda pagado. La carta, el carrito, el botón de pago y el panel lo avisan.

**Cada demo es privada y temporal.** «Probar la demo» crea una cuenta y un negocio nuevos para cada visitante, con una carta de ejemplo. Nadie ve ni modifica la demo de otro. Al abrir una demo nueva se borran las de más de 24 horas, con sus pedidos, cobros y fotos.

**Cocina y caja en el mismo celular o en otro.** El dueño puede crear usuarios de caja y cocina. Cocina ve los platillos de cada pedido en tres columnas (Nuevos, En preparación, Listos), con un aviso sonoro. Caja cobra en efectivo y cancela pedidos sin pagar.

Quedan fuera las notificaciones con el navegador cerrado, el reparto, el inventario y el timbrado de facturas.

## Arquitectura

```
Navegador ──▶ web (Nginx + React/Vite) ──/api/──▶ api (FastAPI) ──▶ db (PostgreSQL 16, RLS)
                                                     │
                     ┌───────────────┬───────────────┼──────────────────┐
                     ▼               ▼               ▼                  ▼
                 Pey (CoDi)     Resend (correo)  OpenRouter (foto)  Photon (direcciones,
                 push, cuentas  código de acceso  lectura de carta   desde el navegador)
                 y webhook
```

Docker Compose con tres servicios: `web`, `api` y `db`. Solo `web` se publica, en `127.0.0.1:8585`; en producción lo expone un túnel de Cloudflare. PostgreSQL no se publica al host. No hay Redis, colas ni Kubernetes: los topes y la limpieza viven en la base.

### API (`apps/api`)

Python 3.13, FastAPI, SQLAlchemy 2 (SQL explícito) y Alembic.

- **Dinero en centavos enteros**, nunca float. Los totales se calculan en el servidor; el cliente solo manda productos y cantidades. A Pey se le envían pesos.
- **Pedidos idempotentes**: cada pedido lleva un `Idempotency-Key` guardado en la base, así un doble clic no crea dos pedidos.
- **Máquina de estados del pedido**: `awaiting_payment → paid → preparing → ready → completed`, o `cancelled` solo antes de pagar. El servidor rechaza con 409 cualquier salto.
- **Fuera de horario** el servidor no acepta pedidos.
- **Sesión** por cookie con JWT (issuer y audience `tuwebmx-menus`, 12 horas) y token CSRF en cada escritura.

Rutas por área:

| Área | Archivo | Qué hace |
|---|---|---|
| Acceso | `routes/auth.py` | Código de 8 dígitos por correo y sesión. |
| Demo | `routes/demo.py` | Crea la demo de cada visitante y borra las viejas. |
| Negocio | `routes/businesses.py` | Datos, horario, usuarios de caja y cocina, y la CLABE registrada en Pey. |
| Carta | `routes/catalog.py` | Categorías, platillos y fotos. |
| Importar | `routes/imports.py`, `extraction.py` | Foto de la carta → borrador → publicar. |
| Pedidos | `routes/orders.py` | Pedido, cobro CoDi, transiciones y efectivo. |
| Público | `routes/public.py` | Carta pública `/m/{slug}` y estado del pedido para el comensal. |
| Webhook | `routes/pey_webhook.py` | Confirmación de pago de Pey, con firma verificada. |
| Reportes | `routes/reports.py` | Ventas del día, pagos en CSV y ventas en Excel. |

### Base de datos y aislamiento

- **Tenencia con Row Level Security** en todas las tablas del negocio, con `FORCE ROW LEVEL SECURITY`. La app se conecta como `menus_app`, sin privilegios para saltarse RLS; cada transacción fija negocio, usuario y tipo de acceso con `set_config`.
- **La membresía es la autoridad**: se ignora cualquier `business_id` que mande el cliente si no hay membresía.
- **Lo público o entre negocios** pasa por funciones `SECURITY DEFINER` acotadas: resolver un slug, leer un pedido por su token, registrar el uso de push y borrar demos viejas.
- **Migraciones**: `b0_baseline` a `b7_demo_purge`.

### Cobro con Pey

1. El comensal escribe su celular y la API manda `POST /codi/pn` a Pey.
2. Pey envía el push CoDi a la app de su banco y el comensal lo autoriza.
3. Pey avisa por webhook firmado. La API compara el importe y la cuenta destino contra el intento guardado; solo si coinciden el pedido pasa a `paid`.
4. Mientras tanto, la pantalla del comensal consulta el estado y lo muestra en cuanto cambia.

Protecciones:
- Topes de push por celular y globales por hora.
- Un pedido con cobro confirmado no acepta otro.
- Los webhooks de transacciones que no nacieron aquí se ignoran.
- Sin `PEY_API_KEY` el cobro se simula y queda rotulado como simulación.
- En la demo con clave real nunca se simula: el cobro es de `DEMO_REAL_MAX_CENTAVOS` (100 = $1.00).

**CLABE del negocio.** Al guardarla se valida el dígito verificador y se registra en Pey (`POST /bank-account`). Banxico la activa en hasta 5 días hábiles; el panel muestra el estado (pendiente, en proceso, activa o error con el motivo de Pey) y lo actualiza consultando a Pey. Nunca se devuelve la CLABE completa, solo sus últimos 4 dígitos. Un negocio real no recibe cobros CoDi hasta que su cuenta está activa; las demos nunca registran cuentas.

### Acceso por código

`POST /auth/code` manda por Resend un código de 8 dígitos que vence en 10 minutos:
- En la base se guarda solo su HMAC-SHA256.
- Pedir un código nuevo invalida el anterior.
- Admite 5 intentos por código.
- Topes: 5 códigos por correo cada 15 minutos y 300 por hora en total.

`POST /auth/code/verify` abre la sesión y crea la cuenta si no existía.

### Lectura de la carta

La foto se normaliza en el servidor y se manda a OpenRouter:
- Modelo `meta/muse-ember-1.1:free` (gratuito), con `anthropic/claude-haiku-5.5` de respaldo.
- El resultado es un borrador que el dueño revisa; un precio ilegible queda vacío para que lo corrija.
- Si el modelo falla, se dice (502) en vez de inventar platillos.
- Sin `OPENROUTER_API_KEY` la foto no sale del servidor y se usa un borrador de ejemplo.

### Web (`apps/web`)

React con Vite y TypeScript, servido por Nginx, que también hace de proxy de `/api/`.

| Ruta | Pantalla |
|---|---|
| `/` | Portada. |
| `/entrar`, `/empezar` | Acceso con código. |
| `/empezar/:paso` | Alta guiada. |
| `/panel` | Inicio del negocio: estado, abrir y cerrar, ventas del día, pendientes y QR. |
| `/panel/carta` | Importar la carta, agotados, quitar y agregar platillos. |
| `/panel/negocio` | Datos, dirección y horario. |
| `/panel/cobros` | CLABE para CoDi. |
| `/panel/caja` | Caja. |
| `/panel/cocina` | Cocina. |
| `/m/:slug` | Carta pública. |
| `/m/:slug/pedir` | Carrito, pago y ticket del pedido. |
| `/privacidad` | Aviso de privacidad. |

Componentes clave:
- `AddressPicker`: autocompletado con Photon limitado a México, geolocalización y la opción de usar la dirección tal como se escribió.
- `MenuImporter`: importar la carta desde foto.
- `ShareMenu`: QR, copiar, WhatsApp e imprimir.
- `MenuHeader`: cabecera del negocio con franja de demo.

La identidad visual usa el azulejo de Talavera como logo e ícono del sitio.

## Arranque

Requiere Docker.

```bash
cp .env.example .env        # cambia las contraseñas y JWT_SECRET
docker compose up -d --build
docker compose run --rm api alembic upgrade head
```

Abre http://localhost:8585. Los valores `change-me` del ejemplo no son secretos y no deben usarse fuera de esta máquina. Para servir por HTTPS pon `SESSION_COOKIE_SECURE=true`.

## Variables

| Variable | Uso |
|---|---|
| `DEPLOYMENT_MODE` | `saas` (varios negocios) o `single` (un solo negocio). La demo solo existe en `saas`. |
| `POSTGRES_PASSWORD`, `APP_DB_PASSWORD` | Contraseñas del superusuario de migración y del rol `menus_app`. |
| `JWT_SECRET` | Firma de la sesión y llave del HMAC de los códigos. |
| `SESSION_COOKIE_SECURE` | `true` detrás de HTTPS. |
| `PEY_API_KEY`, `PEY_WEBHOOK_SECRET` | Cobro real con Pey. Vacías, el cobro se simula. |
| `PEY_PHONE_LIMIT_PER_HOUR`, `PEY_GLOBAL_LIMIT_PER_HOUR` | Topes de push CoDi (3 y 60). |
| `RESEND_API_KEY`, `MAIL_FROM` | Envío del código de acceso por la API de Resend; si no responde, por su SMTP (`smtp.resend.com:465`) con la misma clave. Sin ellas, entrar por código responde 503. |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | Lectura de la foto de la carta. |
| `UPLOAD_DIR` | Fotos subidas (volumen `uploads`). |
| `DEMO_ENABLED` | Muestra «Probar la demo». |
| `DEMO_REAL_MAX_CENTAVOS` | Importe real que cobra la demo (100 = $1.00). |
| `DEMO_PEY_BANK_ACCOUNT_ID` | Cuenta Pey donde deposita la demo; vacía, la ligada a la API key. |
| `DEMO_MAX_AGE_HOURS` | Horas que vive una demo antes de borrarse (24; mínimo 1). |

`.env` nunca entra al repositorio. El celular de quien paga se usa solo para enviar el push y no crea una cuenta.

## Pruebas

La suite TRUNCA tablas: córrela contra una base aparte, nunca contra la de producción. Las pruebas bloquean cualquier llamada real a Pey, Resend y OpenRouter.

```bash
docker compose exec db createdb -U menus menus_test
set -a; . ./.env; set +a
docker compose run --rm --no-deps -v "$PWD/apps/api:/app" -w /app \
  -e DATABASE_URL="postgresql+psycopg://menus_app:${APP_DB_PASSWORD}@db:5432/menus_test" \
  -e MIGRATION_DATABASE_URL="postgresql+psycopg://menus:${POSTGRES_PASSWORD}@db:5432/menus_test" \
  -e SESSION_COOKIE_SECURE=false -e PEY_API_KEY= -e RESEND_API_KEY= -e OPENROUTER_API_KEY= \
  api sh -c "pip install -q pytest && python -m pytest -q"
```

Son 85 pruebas, entre ellas:
- aislamiento entre negocios (RLS);
- pedidos idempotentes y estados;
- cobro Pey y webhook;
- tope de $1 en la demo;
- código de acceso;
- CLABE;
- lectura de la carta;
- limpieza de demos.

Web: `cd apps/web && npm ci && npm run lint && npm run build`.
