# AGENTS.md — TuWebMX Menús
Lee primero SPEC-TuWebMX-Menus-v0.3.md, luego docs/adr/ y docs/implementation-plan.md. Si el brief de B0 es más específico que el árbol orientativo de la spec, manda el brief.
Stack fijado: Python 3.13, FastAPI 0.165.0, Pydantic 2.14.4, SQLAlchemy 2.0.58, Alembic 1.20.1, PostgreSQL 16, React/Vite, Node 22, Nginx.
Docker Compose con los servicios web, api y db. El código vive en la raíz del repositorio, no dentro de tuwebmx-menus/. No añadas Redis, Celery ni Kubernetes.
No llames a Pey con dinero real. La API de producción es https://api.pey.mx. El sandbox está anunciado y no existe. Las pruebas usan FakePaymentProvider.
Las llamadas reales siguen bloqueadas hasta que exista una API key autorizada. No inventes endpoints, campos ni capacidades de Pey.
No hagas commit de secretos. .env no entra al repositorio. .env.example solo lleva placeholders. No pongas claves, JWT_SECRET ni datos bancarios en Git, logs ni frontend.
El dinero interno son centavos enteros, nunca float. Los totales del pedido se calculan en el servidor. La clave de idempotencia vive en la base de datos.
Membership es la autoridad de permisos. Se ignora el business_id enviado por el cliente. Issuer y audience del JWT son tuwebmx-menus.
B1 no ha empezado. Este andamiaje no incluye políticas RLS ni pruebas de B1. No inicialices git ni hagas commit salvo petición explícita del usuario.
