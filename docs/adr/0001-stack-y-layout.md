# ADR 0001: Stack y layout

- Estado: aceptado
- Fecha: 2026-12-02

## Contexto

La spec v0.3 aprueba un monolito modular con Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PostgreSQL, React/TypeScript con Vite y Docker Compose, y deja las versiones exactas para fijarlas en B0. Su árbol de carpetas es orientativo y anida el proyecto en `tuwebmx-menus/`. El repositorio de trabajo es `/home/anuarbarrera/hackatonNacional`. El tablero de pedidos necesita actualización mientras está abierto. No hay requisito de escala que justifique broker, caché externa ni orquestador.

## Decisión

Stack fijado:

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

El código vive en la raíz del repositorio, no dentro de un directorio anidado `tuwebmx-menus/`. No hay Redis, Celery ni Kubernetes.

`DEPLOYMENT_MODE=single` rechaza un segundo negocio cuando ya existe el primero. `saas` permite muchos negocios. La modalidad la fija el servidor, no el cliente.

El polling del tablero de pedidos cada 4 segundos es P0. SSE queda fuera de B0 y no es requisito de P0.

## Consecuencias

- Las versiones de Python y de las librerías del API se fijan en el lockfile de `apps/api`. Cambiar un pin exige otro ADR.
- `apps/api` y `apps/web` cuelgan de la raíz. B0 no crea `app/domains/` ni `app/infrastructure/`.
- Compose no añade un servicio worker. El procesamiento en segundo plano, si hace falta más adelante, sigue la spec: tarea del mismo backend con lease en PostgreSQL, sin broker.
- Nginx, en el servicio `web`, sirve el estático y hace proxy de `/api/` hacia `api:8000`. PostgreSQL no se publica al host.
- El tablero P0 consulta cada 4 segundos, con backoff ante errores. No se promete aviso con el navegador cerrado. Web Push sigue en P1.
- La instalación limpia de ambas modalidades es F13, bloque B6. B0 solo deja el esqueleto de Compose.
