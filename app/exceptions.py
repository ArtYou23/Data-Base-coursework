import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


async def database_exception_handler(
    request: Request,
    exc: psycopg.Error,
) -> JSONResponse:
    if isinstance(exc, psycopg.errors.UniqueViolation):
        status_code = 409
        code = "UNIQUE_VIOLATION"
        message = "Запись с такими данными уже существует"

    elif isinstance(exc, psycopg.errors.ForeignKeyViolation):
        status_code = 409
        code = "FOREIGN_KEY_VIOLATION"
        message = "Нарушена ссылочная целостность данных"

    elif isinstance(exc, psycopg.errors.CheckViolation):
        status_code = 422
        code = "CHECK_VIOLATION"
        message = "Данные нарушают ограничения базы данных"

    elif isinstance(exc, psycopg.errors.NotNullViolation):
        status_code = 422
        code = "NOT_NULL_VIOLATION"
        message = "Не заполнено обязательное поле"

    elif isinstance(exc, psycopg.errors.ExclusionViolation):
        status_code = 409
        code = "EXCLUSION_VIOLATION"
        message = "Обнаружен конфликт данных"

    elif isinstance(exc, psycopg.OperationalError):
        status_code = 503
        code = "DATABASE_UNAVAILABLE"
        message = "База данных недоступна"

    else:
        status_code = 500
        code = "DATABASE_ERROR"
        message = "Внутренняя ошибка базы данных"

    return JSONResponse(
        status_code=status_code,
        content={
            "code": code,
            "message": message,
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(
        psycopg.Error,
        database_exception_handler,
    )