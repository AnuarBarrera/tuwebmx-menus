# Progreso

B0 quedó levantado el 2 de diciembre de 2026.

B1 está en marcha el mismo día: registro, sesión, negocios, horarios, catálogo, archivos y menú público. La suite de API pasó 14 pruebas contra PostgreSQL, incluido el aislamiento RLS. Falta el rechazo de un producto agotado al confirmar un pedido; eso entra en B3.

## Bloqueos

- Proveedor de visión sin elegir.
- API key de Pey ausente.
- Sin sandbox de Pey.

Las llamadas reales a `https://api.pey.mx` mueven dinero real y siguen bloqueadas hasta que exista una key autorizada. Las pruebas usan `FakePaymentProvider`.
