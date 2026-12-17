from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
import psycopg

from app.database import get_connection
from app.exceptions import register_exception_handlers

app = FastAPI(
    title="Coworking API",
    description="Система управления бронированием коворкингов",
    version="1.0.0",
)

register_exception_handlers(app)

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
