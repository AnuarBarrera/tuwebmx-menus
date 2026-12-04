from fastapi import FastAPI, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.db import check_database
from app.routes.auth import router as auth_router
from app.routes.businesses import router as businesses_router
from app.routes.catalog import router as catalog_router
from app.routes.demo import router as demo_router
from app.routes.imports import router as imports_router
from app.routes.orders import router as orders_router
from app.routes.pey_webhook import router as pey_webhook_router
from app.routes.public import router as public_router
from app.routes.reports import router as reports_router

app = FastAPI()
app.include_router(auth_router, prefix="/api/v1")
app.include_router(businesses_router, prefix="/api/v1")
app.include_router(catalog_router, prefix="/api/v1")
app.include_router(demo_router, prefix="/api/v1")
app.include_router(public_router, prefix="/api/v1")
app.include_router(imports_router, prefix="/api/v1")
app.include_router(orders_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(pey_webhook_router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
def invalid_request(_, __) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": "datos inválidos"})


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/ready")
def ready(response: Response) -> dict[str, str]:
    if not check_database():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ok"}