from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse

from app.database import get_connection
from app.dependencies import (
    require_catalog_access,
    require_client_or_admin,
)
from app.exceptions import register_exception_handlers
from app.routers import (
    bookings,
    branches,
    equipment,
    maintenance,
    payments,
    room_types,
    rooms,
    services,
    tariffs,
)


app = FastAPI(
    title="Coworking API",
    description="Система управления бронированием коворкингов",
    version="1.0.0",
)

register_exception_handlers(app)


catalog_dependencies = [Depends(require_catalog_access)]

app.include_router(
    branches.router,
    dependencies=catalog_dependencies,
)

app.include_router(
    room_types.router,
    dependencies=catalog_dependencies,
)

app.include_router(
    equipment.router,
    dependencies=catalog_dependencies,
)

app.include_router(
    services.router,
    dependencies=catalog_dependencies,
)

app.include_router(
    rooms.router,
    dependencies=catalog_dependencies,
)

app.include_router(
    tariffs.router,
    dependencies=catalog_dependencies,
)

app.include_router(
    maintenance.router,
    dependencies=[Depends(require_client_or_admin)],
)

app.include_router(bookings.router)

app.include_router(
    payments.router,
    dependencies=[Depends(require_client_or_admin)],
)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["Состояние системы"])
def health_check():
    return {"status": "ok"}


@app.get("/health/db", tags=["Состояние системы"])
def database_health_check():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database() AS database")
            result = cur.fetchone()

    return {
        "status": "ok",
        "database": result["database"],
    }