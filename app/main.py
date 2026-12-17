from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
import psycopg

from app.database import get_connection

app = FastAPI(
    title="Coworking API",
    description="Система управления бронированием коворкингов",
    version="1.0.0",
)

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/health/db")
def database_health_check():
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database() AS database")
                result = cur.fetchone()

        return {
            "status": "ok",
            "database": result["database"],
        }

    except psycopg.OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="База данных недоступна",
        ) from exc