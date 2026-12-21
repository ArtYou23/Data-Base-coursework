from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse

from app.database import get_connection
from app.dependencies import (
    require_catalog_access,
    require_client_or_admin,
    require_report_access,
)
from app.exceptions import register_exception_handlers
from app.routers import (
    auth,
    bookings,
    branches,
    equipment,
    maintenance,
    payments,
    reports,
    room_types,
    rooms,
    services,
    tariffs,
    users,
)
from app.schemas.errors import ErrorResponse


app = FastAPI(
    title="Coworking API",
    description="Система управления бронированием коворкингов",
    version="1.0.0",
    responses={
        500: {
            "model": ErrorResponse,
            "description": "Внутренняя ошибка сервера",
        },
        503: {
            "model": ErrorResponse,
            "description": "База данных недоступна",
        },
    },
)

register_exception_handlers(app)


protected_responses = {
    401: {
        "model": ErrorResponse,
        "description": "Необходима авторизация",
    },
    403: {
        "model": ErrorResponse,
        "description": "Недостаточно прав",
    },
    422: {
        "model": ErrorResponse,
        "description": "Ошибка проверки входных данных",
    },
}

catalog_dependencies = [Depends(require_catalog_access)]


app.include_router(
    auth.router,
    responses={
        422: {
            "model": ErrorResponse,
            "description": "Ошибка проверки входных данных",
        },
    },
)

app.include_router(
    users.router,
    responses=protected_responses,
)

app.include_router(
    branches.router,
    dependencies=catalog_dependencies,
    responses=protected_responses,
)

app.include_router(
    room_types.router,
    dependencies=catalog_dependencies,
    responses=protected_responses,
)

app.include_router(
    equipment.router,
    dependencies=catalog_dependencies,
    responses=protected_responses,
)

app.include_router(
    services.router,
    dependencies=catalog_dependencies,
    responses=protected_responses,
)

app.include_router(
    rooms.router,
    dependencies=catalog_dependencies,
    responses=protected_responses,
)

app.include_router(
    tariffs.router,
    dependencies=catalog_dependencies,
    responses=protected_responses,
)

app.include_router(
    maintenance.router,
    dependencies=[Depends(require_client_or_admin)],
    responses=protected_responses,
)

app.include_router(
    bookings.router,
    responses=protected_responses,
)

app.include_router(
    payments.router,
    dependencies=[Depends(require_client_or_admin)],
    responses=protected_responses,
)

app.include_router(
    reports.router,
    dependencies=[Depends(require_report_access)],
    responses=protected_responses,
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