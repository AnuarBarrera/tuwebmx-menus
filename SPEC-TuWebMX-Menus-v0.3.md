# TuWebMX Menús — Product & Engineering Specification

**Versión:** 0.3 · **Fecha:** 30 de noviembre de 2026 · **Estado:** stack y arquitectura aprobados; contratos externos pendientes · **Entrega objetivo:** 12 de diciembre de 2026 (fecha interna conservadora; confirmar cierre oficial).

## 1. Visión e hipótesis
Permitir que un negocio de comida transforme su menú físico en un canal digital de pedidos y cobros bancarios sin contratar desarrollo a medida. Validar que un comercio puede publicar un menú desde fotografías, recibir un pedido y verificar un pago Pey/CoDi de extremo a extremo. La IA reduce el costo de incorporación; el pago digital reduce la dependencia del efectivo. No se presupone que el efectivo vaya a desaparecer ni que los criterios del hackathon estén confirmados.

## 2. Usuarios y modalidades
- Propietario: administra negocio, catálogo, horarios, disponibilidad, configuración de cobro y ventas.
- Operador: atiende pedidos y modifica disponibilidad de su negocio.
- Comprador: consulta menú y realiza pedidos sin cuenta obligatoria.
- Administrador de plataforma: administra tenants sin acceso indiscriminado a sus secretos.

SaaS: múltiples negocios, URL pública `https://menus.tuwebmx.com/m/{slug}`. Single-tenant: mismo código e imágenes de contenedor, un negocio por instalación, dominio configurable. La modalidad se define por configuración del servidor, nunca por parámetros del cliente. El alta pública de negocios queda deshabilitada en single-tenant después de inicializarlo. Un negocio con web existente puede enlazar su menú sin migrar su sitio. Self-hosted no implica automáticamente licencia open source; decisión pendiente.

## 3. Alcance funcional
| ID | Requisito | Criterio de aceptación |
|---|---|---|
| F01 | Registro y autenticación | Propietario crea cuenta y negocio; no accede a otros tenants. |
| F02 | Perfil comercial | Nombre, slug único, logo opcional, zona horaria, dirección y enlace Maps editables. |
| F03 | Catálogo | CRUD categorías y productos, descripción, imagen opcional, precio MXN y disponibilidad. |
| F04 | Importación IA | Una o varias fotos generan borrador estructurado; revisión humana obligatoria antes de publicar. |
| F05 | Menú público | URL compartible, responsive, sin login; muestra precios, horarios y disponibilidad. |
| F06 | Horarios | Horarios semanales, cierre manual, intervalos nocturnos; fuera de horario no se aceptan nuevos pedidos. |
| F07 | Pedido | Carrito, cantidades, nombre o alias opcional, referencia de mesa o recogida opcional; total calculado por servidor. |
| F08 | Disponibilidad | Operador marca agotado y repone; servidor rechaza productos no disponibles al confirmar pedido. |
| F09 | Cobro | Generar solicitud Pey asociada a pedido y monto exacto; QR como flujo mínimo sujeto a API real. |
| F10 | Verificación | Pago confirmado exclusivamente mediante evidencia autenticada del proveedor; nunca por captura de pantalla o afirmación del comprador. |
| F11 | Operación | Panel de pedidos con actualización automática mediante polling; SSE opcional, aviso visual y sonido opcional tras interacción del operador. |
| F12 | Tesorería básica | Historial de pagos, referencias, montos, estados, totales diarios de pagos confirmados y CSV. |
| F13 | Distribución | Instalación limpia en ambas modalidades con documentación y configuración de ejemplo. |

Prioridad P0: F01–F13 en versión mínima. P1: Web Push con service worker y permiso explícito, push de cobro Pey si la API lo soporta, imágenes de producto adicionales, stock cuantitativo. El panel abierto con polling es suficiente para P0; no prometer notificaciones con navegador cerrado sin implementar Web Push. No implementar delivery, facturación, inventario de ingredientes, promociones complejas, comisiones, suscripciones cobradas automáticamente, pagos agénticos, reembolsos automáticos ni POS completo.

## 4. Flujos principales
### Alta y publicación
Registro → negocio → carga de fotos o captura manual → borrador IA → revisión de productos/precios → publicación → URL/QR de acceso al menú. El QR de acceso y el QR de cobro son objetos diferentes.
### Compra
Menú → carrito → validación de horario/disponibilidad/precios → creación de pedido y snapshot de líneas → solicitud de cobro → autorización bancaria por comprador → verificación → aviso de pedido pagado → preparación → entrega.
### Excepciones
Pago pendiente: mostrar estado y permitir consulta sin generar otro cobro automáticamente. Expirado: permitir nuevo intento solo cuando se conoce el estado terminal del anterior. Pago tardío, duplicado o discrepante: registrar incidencia y revisión manual; nunca ocultar dinero recibido. Si el proveedor falla, conservar pedido y mostrar estado recuperable. Si cambia precio antes de confirmar, pedir aceptación del nuevo total. Agotado después de crear pedido: operador resuelve incidencia; no prometer reserva de inventario cuantitativo en P0.

## 5. Arquitectura aprobada y principios PoC
Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PostgreSQL, React/TypeScript con Vite y Docker Compose. Monolito modular. Versiones compatibles fijadas en B0 mediante lockfiles. Simple-first, portable-first, modular-first, security-first y PoC-first: no microservicios, Kubernetes, Redis, Celery, brokers ni abstracciones especulativas. No optimizar para escala no demostrada.

Dominios: `accounts`, `businesses`, `catalog`, `menu_imports`, `orders`, `payments`, `notifications`, `reporting`. Separar lógica comercial, persistencia y adaptadores externos sin imponer capas vacías. React consume FastAPI; OpenAPI y Pydantic son fuente de contratos HTTP. Generar tipos TypeScript desde OpenAPI si resulta sencillo; comprobar compatibilidad en CI. Backend como autoridad de importes, pedidos, pagos y permisos.

### Estructura orientativa
```text
tuwebmx-menus/
  apps/api/app/domains/
  apps/api/app/infrastructure/
  apps/api/tests/
  apps/api/alembic/
  apps/web/src/
  docs/adr/
  docker-compose.yml
  .env.example
  AGENTS.md
  SPEC-TuWebMX-Menus.md
```

### Identidad y aislamiento
- Auth propia mínima: registro, login, logout, JWT de vida corta, contraseñas con Argon2id mediante biblioteca mantenida. Validar firma, algoritmo permitido, expiración, issuer y audiencia; no aceptar roles aportados por cliente. Membership es la autoridad de permisos en cada petición. Propuesta: cookie HttpOnly, Secure en HTTPS, SameSite y protección CSRF para mutaciones; sesión corta y revocable mediante registro de sesión en DB, sin refresh complejo. B0 fija contrato y pruebas. No implementar OAuth, MFA ni recuperación por correo en P0.
- PostgreSQL RLS nativo como defensa adicional en tablas de negocio; políticas explícitas USING/WITH CHECK, rol runtime sin superusuario, BYPASSRLS ni propiedad de tablas; FORCE ROW LEVEL SECURITY cuando corresponda. Rol de migración separado. Contexto tenant fijado por servidor tras autorización, local a transacción (SET LOCAL o set_config con ámbito local), nunca persistente en conexiones del pool. Probar ausencia de contexto y reutilización de conexiones. Membership y resolución pública de slug requieren rutas de acceso estrechas y explícitas; documentar políticas sin recursión ni bypass general.
- Checkout anónimo, jobs y eventos de pago resuelven tenant mediante slug, token o referencia autenticada; nunca confiar en business_id del cliente. Claves foráneas compuestas y restricciones DB garantizan coherencia tenant. Operaciones críticas atómicas mediante transacciones SQLAlchemy/PostgreSQL; no mantener transacciones abiertas durante llamadas externas. Persistir intención de cobro antes de llamar al proveedor y reconciliar resultados inciertos.
- Archivos: adaptador de almacenamiento local con volumen persistente, nombres aleatorios, originales privados y acceso autorizado por API; solo imágenes aprobadas del catálogo se sirven públicamente. Validar contenido y tamaño, evitar path traversal y ejecución de archivos. No requerir S3 ni servicios de storage externos.
- Notificaciones P0: polling autenticado del tablero cada 3–5 segundos mientras está abierto, backoff ante errores y recuperación al reconectar. SSE opcional si no compromete calendario; no equivale a Web Push con navegador cerrado. Sin WebSockets obligatorios.
- Importación IA y reconciliación: estado persistente en PostgreSQL, timeouts y reintentos acotados. Preferir ejecución simple con recuperación de pendientes; si se necesita procesamiento en segundo plano, usar tarea del mismo backend con lease DB y recuperación tras reinicio, sin broker. No depender exclusivamente de tareas en memoria para cobros. B0 define mecanismo mínimo y pruebas de recuperación.

### Distribución
Tres servicios Compose: `web` (Nginx sirve React compilado y proxy `/api`), `api` (FastAPI/Uvicorn), `db` (PostgreSQL). Volúmenes persistentes para DB e imágenes; DB no publicada a internet. Migraciones mediante comando explícito o paso de arranque controlado, sin carreras. Healthchecks, configuración por entorno, secretos fuera de Git, HTTPS en despliegue público. Instalación documentada con `docker compose up -d --build` tras configurar entorno y migraciones según README.
SaaS: múltiples negocios en una instancia. Single-tenant: mismas imágenes y migraciones, DB propia, dominio configurable y alta inicial única garantizada incluso bajo concurrencia. No depende del SaaS central. Probar instalación limpia y persistencia en ambos modos. Los proveedores IA y Pey siguen siendo dependencias externas para sus funciones; modo fake solo para pruebas/demo identificada. No exigir infraestructura gestionada.

## 6. Modelo de datos lógico
- Business: UUID, slug, nombre, zona horaria IANA, moneda MXN, estado, dirección, maps_url, logo, timestamps.
- User: UUID, email único normalizado, password_hash, estado, timestamps.
- Session: identificador, user_id, expiración, revocación; sin almacenar JWT en claro.
- Membership: user_id (FK a User), business_id, role; unicidad por usuario/negocio.
- BusinessHours: negocio, día, apertura/cierre; admitir varios intervalos y cruce de medianoche.
- Category/Product: business_id, nombre, orden; producto con precio en centavos enteros, descripción, imagen, disponible, publicado.
- MenuImport: negocio, imágenes, estado, resultado estructurado, errores, versión de esquema, timestamps.
- Order: negocio, UUID, token público opaco, estado operativo, total_centavos, moneda, idempotency_key, timestamps.
- OrderLine: order_id, product_id, nombre y precio unitario congelados, cantidad, subtotal.
- PaymentAttempt: negocio, pedido, proveedor, referencia externa, importe, moneda, estado, idempotency_key, expiración si existe.
- PaymentEvent: proveedor, identificador externo o clave deduplicable documentada, intento, estado, timestamps, payload mínimo protegido.
- AuditEvent: negocio, actor, acción, entidad, fecha; sin secretos ni datos bancarios innecesarios.

Restricciones: montos no negativos, cantidades positivas, referencias externas únicas en su ámbito, coherencia tenant entre relaciones, claves idempotentes con unicidad DB. Nunca usar float para dinero. No borrar ventas históricas al editar catálogo. Timestamps UTC; reportes por zona horaria del comercio.

## 7. Estados e invariantes
Pedido: `awaiting_payment → paid → preparing → ready → completed`; cancelación antes de pago únicamente cuando no exista cobro confirmado o indeterminado. Incidencias posteriores se registran aparte sin borrar evidencia financiera.
Pago: `created → pending → confirmed | failed | expired`; `unknown` para resultado incierto y reconciliación. Estados del proveedor se traducen explícitamente. Eventos tardíos pueden acreditar un pago antes considerado expirado: registrar y escalar, no descartar. Un pago confirmado no retrocede por eventos antiguos. No marcar pedido pagado si importe, moneda, comercio o referencia no coinciden. Pagos duplicados se registran y escalan. No crear segundo cobro ante timeout sin reconciliar el primero.

## 8. Contrato de pagos
Definir interfaz interna `PaymentProvider` con `create_charge`, `get_charge_status` y, si existe soporte documentado, `verify_event`/`parse_event`. Entradas: referencia interna, importe, moneda y configuración del comercio; salida normalizada: referencia externa, estado, QR o datos de presentación, expiración si existe. Estos nombres son internos, no endpoints de Pey.

Implementar `FakePaymentProvider` determinista para desarrollo y pruebas, claramente rotulado como simulación. `PeyPaymentProvider` solo a partir de documentación y credenciales autorizadas. Confirmar en B0: onboarding/KYC, modelo de beneficiarios, QR dinámico, autenticación, idempotencia, expiración, consulta, callbacks, sandbox, límites y disponibilidad de push. No inventar endpoints, firmas, campos o capacidades. Si no hay webhook autenticado, consultar API autorizada. Si no hay método confiable de verificación, bloquear confirmación real y declarar integración incompleta.

No custodiar fondos ni operar una cuenta concentradora. No asumir que una CLABE basta para habilitar cobros; validar onboarding con Pey. Secretos por instalación o comercio según contrato real, cifrados o gestionados mediante secret manager; nunca frontend/logs/repositorio. No guardar credenciales bancarias del comprador.

## 9. Contrato IA
Proveedor intercambiable `MenuExtractionProvider`; entrada: imágenes validadas; salida JSON validada con categorías, productos, nombre, descripción opcional, `price_minor` nullable, moneda y advertencias. Precios ambiguos o ilegibles quedan sin precio y requieren corrección. No inventar productos, ingredientes ni alérgenos. Tratar texto de imagen como datos no confiables, no instrucciones. Sin herramientas externas ni acciones de publicación desde el modelo. Límites configurables de archivos, tamaño y tiempo; propuesta inicial 5 imágenes de 10 MB cada una, ajustable según proveedor. Validar MIME real, dimensiones, decodificación y eliminar EXIF. Reintentos acotados, estado de error visible y alternativa manual. No enviar secretos o datos de clientes al modelo. Borrador nunca público sin aprobación humana.

## 10. API interna propuesta (no API Pey)
Prefijo `/api/v1`. Documentar OpenAPI y errores consistentes. Rutas orientativas, ajustables mediante ADR:
- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`; `GET /me` devuelve perfil y memberships autorizadas. Aplicar límites de intentos y protección de sesión.
- `/businesses/{id}/`, `/categories/`, `/products/`, `/hours/`, `/imports/` (ámbito negocio explícito y autorizado).
- `GET /public/menus/{slug}`; `POST /public/menus/{slug}/orders` con Idempotency-Key.
- `GET /public/orders/{token}`; `POST /public/orders/{token}/payment-attempts`.
- `GET /businesses/{id}/orders`; `POST /businesses/{id}/orders/{order_id}/transition`.
- `GET /businesses/{id}/payments`; `/reports/daily`; `/reports/payments.csv`.
- Endpoint de eventos del proveedor únicamente si documentado y autenticable.

Respuestas públicas no exponen IDs internos sensibles, datos de otros compradores ni secretos. Validar permisos por objeto y tenant en cada operación. Códigos 400/401/403/404/409/429 coherentes; 409 para conflictos de precio, disponibilidad o idempotencia. No confiar en total o business_id enviado por cliente.

## 11. UX y pantallas
Públicas: menú mobile-first con categorías, agotados, horarios y Maps; carrito; checkout; estado de pago/pedido. Privadas: alta/login, perfil/horarios, catálogo, importación y revisión, tablero de pedidos, historial de cobros. Estados de carga, vacío, error y recuperación. Español de México, MXN, accesibilidad básica, navegación por teclado, contraste y controles táctiles. Evitar registro obligatorio del comprador. El comercio configura su enlace Maps; no requiere API de mapas en P0.

## 12. Seguridad y requisitos no funcionales
Aislamiento tenant probado en lectura, escritura, exportación y archivos. JWT y sesiones gestionados por FastAPI, protección XSS y CSP, CORS restrictivo; cookies seguras y CSRF si se adopta transporte por cookies, rate limits en auth/checkout/importaciones, validación de uploads, sanitización de texto, protección de tokens públicos y redacción de logs. No exponer trazas internas ni errores sensibles en producción. Verificar firma de eventos según documentación, proteger contra replay y deduplicar. Secretos fuera de Git, `.env.example` sin valores reales. Backups y restauración documentados. Logs estructurados con correlation ID, health/readiness endpoints y métricas básicas de errores de pago/importación. Objetivo de demo: menú usable en móvil y actualización de estado en menos de 10 segundos desde que el backend conoce el cambio; no prometer latencia del banco. Retención y aviso de privacidad pendientes de revisión antes de producción comercial.

## 13. Bloques de implementación
| Bloque | Ventana | Entregable y gate |
|---|---|---|
| B0 | 30 nov | Inspección repo, documentación Pey, ADR, scaffold/plan, riesgos. Gate: contratos reales identificados o bloqueo explícito. |
| B1 | 1–2 dic | Auth, tenants, catálogo, horarios, menú público. Gate: pruebas de aislamiento RLS, autenticación, archivos y publicación. |
| B2 | 3–4 dic | Importación IA y revisión. Gate: fotos de prueba, precios ambiguos y publicación manual. |
| B3 | 5 dic | Carrito, pedidos, snapshots, disponibilidad. Gate: totales y concurrencia/idempotencia. |
| B4 | 6–8 dic | Pagos, adaptador Pey, reconciliación, eventos. Gate: prueba sandbox o real autorizada; fake no equivale a integración. |
| B5 | 9 dic | Panel, polling, SSE opcional, tesorería/CSV. Gate: pedido pagado visible y totales correctos. |
| B6 | 10 dic | SaaS y single-tenant, documentación, E2E y prueba con comercio. Gate: instalación limpia en ambos modos. |
| B7 | 11–12 dic | Correcciones, seguridad, demo, entrega. Congelación de funcionalidades. |

Investigar Pey desde B0 en paralelo al diseño; no esperar a B4 para descubrir limitaciones. Si hay retrasos, eliminar P1 primero, conservar flujo completo y reducir estética, no controles de seguridad.

## 14. Pruebas obligatorias
Pytest para backend unitario e integración con PostgreSQL real; Vitest para frontend y Playwright para E2E. Probar RLS con el rol runtime real, contexto ausente, pool reutilizado, dos tenants, usuario anónimo y roles distintos; probar API, archivos y polling (SSE si se implementa). Verificar que no se puedan modificar estados financieros ni memberships sin autorización. Probar JWT inválido/expirado, revocación de membership, reconexión y recuperación de eventos. Unitarias: dinero, horarios, transiciones, validación de esquema IA. Integración: permisos tenant cruzados, pedido idempotente, precio modificado, producto agotado, cobro duplicado, timeout, evento repetido/desordenado, discrepancia de importe, pago tardío, exportación aislada. E2E: alta → foto → revisión → menú → pedido → cobro → confirmación → preparación → reporte. Probar manualmente móvil y ambos modos de despliegue. Pruebas externas con sandbox o autorización explícita; nunca cobrar dinero real sin autorización. No depender de IA o Pey reales para suite determinista.

## 15. Definition of Done por bloque
Código implementado y revisable; migraciones incluidas; pruebas relevantes pasan; Ruff, pytest, ESLint/typecheck/build según bloque, migraciones Alembic reproducibles y pruebas RLS según bloque; documentación y configuración actualizadas; sin secretos; criterios de aceptación trazables; evidencia reproducible con comandos y resultados reales; bloqueos y deuda declarados. No afirmar PASS si no se ejecutó una prueba. No modificar tests para ocultar defectos. No avanzar si falla un gate crítico sin autorización.

## 16. Entrega y demostración
Repositorio reproducible, README, `.env.example`, compose, migraciones, seed demo ficticio, OpenAPI, ADR, guía de operación y despliegue, reporte de pruebas, matriz de requisitos, video y presentación. Demo objetivo: fotografiar menú, corregir borrador, publicar, pedir desde otro teléfono, autorizar cobro, verificar y mostrar venta. Si solo hay sandbox, rotularlo. Medir tiempo de alta, exactitud de extracción antes de corrección y éxito del flujo de pago; no inventar métricas ni resultados de entrevistas.

## 17. Decisiones pendientes y bloqueos
Stack FastAPI/Python, PostgreSQL, React y Docker Compose aprobado; sustituye íntegramente v0.2. SQLAlchemy, Alembic, Pydantic, JWT, Nginx, almacenamiento local y herramientas de pruebas son decisiones técnicas de partida; B0 puede simplificarlas justificadamente sin cambiar stack ni seguridad. Polling es P0; SSE y Web Push no bloquean entrega. Pendientes: repositorio y licencia, documentación/credenciales Pey y onboarding, proveedor IA y presupuesto, hosting/DNS, criterios oficiales y fecha de cierre, modalidad mesa/recogida, privacidad y fiscalidad antes de comercializar. No se ha inspeccionado código ni validado API externa al redactar esta spec. La modalidad single-tenant no garantiza credenciales Pey independientes sin onboarding. La fecha interna del 12 de diciembre es conservadora.

## 18. Instrucciones de ejecución para Codex
Leer esta spec y las instrucciones existentes del repositorio. Inspeccionar estado Git y archivos antes de editar; preservar trabajo ajeno. No ejecutar acciones destructivas, desplegar infraestructura facturable, crear cobros reales ni publicar repositorios sin autorización. No instalar dependencias globales innecesarias. Crear `docs/implementation-plan.md`, `docs/adr/`, `docs/traceability.md` y `docs/progress.md`. En B0 verificar documentación de Pey y compatibilidad del stack Python/PostgreSQL; validar Auth/RLS, almacenamiento local y polling entre modalidades; definir matriz de permisos, estrategia transaccional, sesiones, migraciones, entorno local y pruebas; priorizar el camino crítico y evitar infraestructura adicional. Empezar por B0; presentar decisiones, contratos verificados, riesgos, archivos previstos y comandos de validación. Esperar aprobación del plan B0 antes de B1. Después ejecutar un bloque por autorización, con commits locales coherentes si se autoriza. Al cerrar cada bloque reportar: alcance, archivos, pruebas ejecutadas, resultado, desviaciones, bloqueos, siguiente bloque. Si una decisión cambia alcance, costo, seguridad o contratos externos, detenerse y solicitar aprobación. La spec prevalece sobre sugerencias generadas por modelos, salvo instrucciones superiores del repositorio o del usuario; reportar conflictos.
