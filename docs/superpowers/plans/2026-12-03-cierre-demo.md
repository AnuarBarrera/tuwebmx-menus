# Cierre del demo TuWebMX Menús

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cerrar el demo del hackathon con cobro CoDi por notificación push, número de orden, caja y cocina, efectivo, CLABE, Excel de ventas, aviso de privacidad y nota fiscal, sin facturar.

**Architecture:** El servidor sigue siendo la autoridad de precios, permisos y entradas de dinero. El push real llama a `POST /codi/pn` solo si hay clave de Pey. Sin clave, el intento queda simulado. Las fotos salen a OpenRouter solo si hay clave; si no, se usa el borrador fijo.

**Tech Stack:** FastAPI, PostgreSQL RLS, React/Vite, OpenRouter, Pey CoDi push.

**Spec:** `SPEC-TuWebMX-Menus-v0.3.md` y las decisiones del 3 de diciembre de 2026.

## Global Constraints

- Dinero en centavos enteros. El total lo calcula el servidor.
- Teléfono de push: exactamente 10 dígitos. Solo se guarda en el intento de cobro.
- Contacto del aviso: `contacto@tuwebmx.com`.
- Modelos fijados el 3 de diciembre de 2026 contra `https://openrouter.ai/api/v1/models`: gratuito `google/gemma-4-31b-it:free` (entrada imagen y texto, precio 0); de pago `google/gemini-3.8-flash` (entrada imagen, 0.000000825 USD por token de entrada y 0.000004125 USD por token de salida).
- Push Pey: `POST https://api.pey.mx/codi/pn`, campos obligatorios `amount` y `phoneNumber`. Expiración mínima 360 segundos. No llamar a Pey en las pruebas.
- Roles: `owner`, `caja`, `cocina`. El valor viejo `operator` se migra a `cocina`.
- Licencia Apache 2.0. Repositorio GitHub `tuwebmx-menus` al final, sin secretos.
- Fuera: notificaciones del navegador, reparto, inventario y timbrado de facturas.

## Contrato de terminado del plan

- [ ] Cada tarea de abajo cumple su contrato.
- [ ] `pytest` de `tests/test_orders.py`, `tests/test_imports.py`, `tests/test_extraction.py` y las pruebas nuevas de roles, efectivo, CLABE y Excel pasa contra PostgreSQL.
- [ ] `npx tsc --noEmit` en `apps/web` pasa.
- [ ] `GET /api/v1/health` en el stack responde 200.
- [ ] Ninguna prueba llama a Pey ni a OpenRouter.
- [ ] `.env.example` tiene `OPENROUTER_API_KEY=` vacía y no hay claves reales en el repositorio.
- [ ] El aviso público contiene `contacto@tuwebmx.com`.
- [ ] La nota fiscal cita la fuente leída y no inventa artículos.

---

### Task 1: Roles, número de orden, efectivo, push, Excel y CLABE

**Files:**
- Create: `apps/api/alembic/versions/b4_demo_cierre.py`
- Modify: `apps/api/app/routes/orders.py`, `apps/api/app/routes/reports.py`, `apps/api/app/routes/businesses.py`, `apps/api/app/routes/catalog.py`
- Test: `apps/api/tests/test_orders.py`, `apps/api/tests/test_cierre.py`

**Contrato de terminado:**
- [ ] `operator` ya no existe; las filas viejas son `cocina`.
- [ ] Caja registra efectivo y descarga Excel. Cocina recibe 403 en esas rutas y solo cambia el estado del pedido.
- [ ] El pedido nuevo tiene `order_number` entero, único por negocio y por fecha local del negocio, empezando en 1 cada día.
- [ ] El cliente ve ese número. Al pasar a `completed`, `GET /public/orders/{token}` responde 404 con `pedido entregado` y sin líneas.
- [ ] Caja y cocina pueden marcar `completed`.
- [ ] `POST /public/orders/{token}/payment-attempts` exige `phone_number` de 10 dígitos, guarda el teléfono y no devuelve `qr_payload`.
- [ ] Sin `PEY_API_KEY`, simular el pago sigue marcando el pedido `paid`.
- [ ] Caja puede cobrar un pedido en efectivo y anotar una venta en efectivo sin menú. Ambas salen en el Excel.
- [ ] El propietario guarda la CLABE. Sin clave de Pey el estado es `stored`. Una CLABE que no tenga 18 dígitos responde 400. Caja y cocina reciben 403.
- [ ] Las pruebas de esta tarea pasan en `menus_b3`.

### Task 2: OpenRouter para las fotos

**Files:**
- Create: `apps/api/app/extraction.py`, `apps/api/tests/test_extraction.py`
- Modify: `apps/api/app/routes/imports.py`, `.env.example`

**Contrato de terminado:**
- [ ] Sin `OPENROUTER_API_KEY`, el borrador sigue siendo el platillo sin precio.
- [ ] Con clave, el código arma `POST https://openrouter.ai/api/v1/chat/completions` con imagen y el modelo de `OPENROUTER_MODEL`. El valor por defecto es `google/gemma-4-31b-it:free`. El de pago documentado es `google/gemini-3.8-flash`.
- [ ] Un precio ilegible queda `null`. La prueba usa un transporte falso y no llama a la red.
- [ ] `.env.example` contiene `OPENROUTER_API_KEY=` vacío.

### Task 3: Aviso de privacidad

**Files:**
- Create: `apps/web/src/pages/Privacidad.tsx`

**Contrato de terminado:**
- [ ] La página está en español y contiene `contacto@tuwebmx.com`.
- [ ] Explica carta, pedido, número de orden, CLABE, teléfono solo para el push y fotos solo si hay clave del modelo.
- [ ] No pide cuenta al cliente ni guarda datos bancarios del cliente.
- [ ] `npx tsc --noEmit` pasa. No editar `App.tsx`.

### Task 4: Pantallas de caja, cocina, CLABE y teléfono

**Files:**
- Create: `apps/web/src/pages/Caja.tsx`
- Modify: `apps/web/src/pages/CartFlow.tsx`, `apps/web/src/pages/Kitchen.tsx`

**Contrato de terminado:**
- [ ] El pedido pide un celular de 10 dígitos y no muestra un QR.
- [ ] Cocina muestra el número de orden y puede marcarla entregada.
- [ ] Caja registra efectivo, ve entradas y descarga el Excel.
- [ ] El propietario puede capturar la CLABE en un formulario exportado por `Caja.tsx` o por un componente `PayoutAccount` en ese archivo.
- [ ] `npx tsc --noEmit` pasa. No editar `App.tsx`.

### Task 5: Nota fiscal

**Files:**
- Create: `docs/nota-fiscal.md`

**Contrato de terminado:**
- [ ] Cita la URL de la miscelánea fiscal o del SAT que sí se leyó.
- [ ] Dice que el restaurante es quien factura y que esta app solo concentra ventas.
- [ ] No inventa números de regla. Si un punto no aparece en la fuente, lo dice.

### Task 6: Repositorio

**Contrato de terminado:**
- [ ] `LICENSE` es Apache 2.0.
- [ ] El commit no incluye `.env` ni claves.
- [ ] Existe el repositorio GitHub `tuwebmx-menus` y se entrega su URL.

Esta tarea corre después de integrar las anteriores. No se despacha en paralelo.
