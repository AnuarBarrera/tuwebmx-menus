# ADR 0005: Dinero e idempotencia

- Estado: aceptado
- Fecha: 2026-12-02

## Contexto

La spec prohíbe float para el dinero, exige totales calculados por el servidor y una `Idempotency-Key` al crear el pedido público. En Pey no hay `Idempotency-Key` documentado para `POST /codi/qr`, un QR admite más de un pago hasta expirar, y un timeout no debe disparar un segundo cobro. Los montos del borde Pey van en pesos MXN.

## Decisión

El dinero interno son centavos enteros, nunca float. Los totales del pedido se calculan en el servidor. La creación pública del pedido lleva `Idempotency-Key`, única en la base de datos por negocio.

En el borde Pey los montos son pesos MXN. `amount: 0` y `expiration: 0` están prohibidos en nuestro adaptador. La clave de idempotencia del cobro vive en nuestra base de datos. Una llamada incierta pasa a `unknown` y no crea un segundo QR.

El polling del tablero cada 4 segundos es P0. SSE queda fuera de B0 y no es requisito de P0.

## Consecuencias

- Precios, subtotales, totales e importes de pago se persisten como centavos enteros, cero o positivos. Las cantidades de línea son enteras positivas. Ningún cálculo de dinero usa float.
- El cliente no impone el total ni el precio. Si el precio cambió antes de confirmar, el servidor pide aceptación del nuevo total.
- La unicidad de la clave de pedido es por negocio. Repetir la misma clave devuelve el pedido ya creado y no abre otro. El conflicto de idempotencia responde 409 cuando la repetición no es compatible.
- El adaptador expresa el monto a Pey en pesos MXN a partir de los centavos. No manda centavos como si fueran pesos.
- Ante timeout o respuesta ilegible de `POST /codi/qr`, el intento queda `unknown`. No se emite otro QR hasta reconciliar el primero con evidencia del proveedor.
- Cada `transactionId` de un QR reutilizable se guarda. El dinero recibido no se descarta aunque el pedido ya tuviera otro pago.
- El tablero abierto hace polling cada 4 segundos. B0 no implementa SSE.
