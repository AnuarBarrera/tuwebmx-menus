# ADR 0004: Frontera Pey

- Estado: aceptado
- Fecha: 2026-12-02

## Contexto

La spec pide confirmar en B0 el contrato real de Pey y no inventar endpoints, firmas, campos ni capacidades. Lo siguiente se verificó en docs.pey.mx el 2026-12-02. El sandbox no está disponible. Una llamada real mueve dinero real. El sistema no custodia fondos ni opera una cuenta concentradora.

## Decisión

- Una API key de instalación, creada en portal.pey.mx. Ningún endpoint público crea API keys.
- Un webhook por API key. Las firmas usan Standard Webhooks. `webhook-id` deduplica.
- `POST /bank-account` registra una CLABE bajo esa key. Obligatorios: `alias`, `name`, `clabe` (18 dígitos), `entity` (`BUSINESS` o `PERSON`). Opcional: `taxId`. La respuesta es `id` y `codiStatus`.
- Estados de la cuenta: `PENDING`, `PROCESSING`, `ACTIVE`, `ERROR`. Solo `ACTIVE` puede recibir pagos. Banxico puede tardar hasta 5 días hábiles. El webhook `bank.account.updated` se dispara solo en la transición a `ACTIVE`. `GET /bank-account/:id` es como se leen los demás estados. `ERROR` expone `errorMessage` en ese GET.
- `POST /codi/qr` envía `bankAccountId` para que el depósito caiga en la CLABE del negocio. Omitirlo deposita en la cuenta ligada a la key de la plataforma. Los montos en la frontera Pey son pesos MXN. Dentro del sistema, el dinero son centavos enteros. `amount: 0` y `expiration: 0` están prohibidos en nuestro adaptador.
- Un QR puede pagarse más de una vez hasta que expira. Cada pago tiene su propio `transactionId`. No hay `Idempotency-Key` documentado en `POST /codi/qr`. Nuestra base de datos guarda la clave de idempotencia. Una llamada incierta pasa a `unknown` y no crea un segundo QR.
- `GET /transaction/:id` lee una transacción liquidada. Un QR no es una transacción. La página `https://docs.pey.mx/docs/api/get-co-di-qr-transactions/` existe y debe releerse antes de programar el adaptador. No inventar sus parámetros.
- Solo producción: `https://api.pey.mx`. El sandbox está anunciado como próximo. Las llamadas reales mueven dinero real y siguen bloqueadas hasta que exista una key autorizada. Las pruebas usan `FakePaymentProvider`.
- Push CoDi (`POST /codi/pn`) es P1.

Nada de lo anterior autoriza a añadir campos, query params o rutas que esta lista no nombra.

## Consecuencias

- `PeyPaymentProvider` no se llama en pruebas ni en demo. `FakePaymentProvider` va rotulado como simulación y no cuenta como integración.
- El adaptador convierte centavos enteros a pesos MXN solo en el borde. Rechaza `amount: 0` y `expiration: 0` antes de salir a la red. No envía `POST /codi/qr` sin `bankAccountId`.
- Solo una cuenta en `ACTIVE` puede originar un cobro. `PENDING`, `PROCESSING` y `ERROR` se consultan con `GET /bank-account/:id`. El webhook no informa esas transiciones.
- El id del QR no se trata como `transactionId`. Cada pago de un mismo QR se registra con el suyo. Un pago repetido se conserva y se escala; no se oculta.
- Si la llamada queda incierta, el intento pasa a `unknown` y no se crea otro QR hasta reconciliar.
- La deduplicación de webhooks usa `webhook-id`. La firma se verifica como Standard Webhooks. Confirmar un pago exige evidencia autenticada del proveedor.
- Quien programe la consulta de pagos de un QR relee `https://docs.pey.mx/docs/api/get-co-di-qr-transactions/` y no adelanta parámetros.
- `POST /codi/pn` no entra en P0.
