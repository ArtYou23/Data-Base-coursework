import logging

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.errors import ErrorResponse


logger = logging.getLogger(__name__)

DATABASE_BUSINESS_ERRORS = {
    "Помещение не найдено": (
        404,
        "ROOM_NOT_FOUND",
    ),
    "Помещение недоступно": (
        409,
        "ROOM_UNAVAILABLE",
    ),
    "Помещение на обслуживании": (
        409,
        "ROOM_UNDER_MAINTENANCE",
    ),
    "На этот период существует бронирование": (
        409,
        "BOOKING_CONFLICT",
    ),
    "Превышена вместимость помещения": (
        422,
        "ROOM_CAPACITY_EXCEEDED",
    ),
    "Некорректное количество гостей": (
        422,
        "INVALID_GUEST_COUNT",
    ),
    "Некорректный период бронирования": (
        422,
        "INVALID_BOOKING_PERIOD",
    ),
    "Пользователь недоступен": (
        409,
        "USER_UNAVAILABLE",
    ),
    "Действующая тарифная ставка не найдена": (
        409,
        "TARIFF_RATE_NOT_FOUND",
    ),
    "Недостаточная длительность аренды": (
        422,
        "INVALID_BOOKING_DURATION",
    ),
    "Некорректный список услуг": (
        422,
        "INVALID_SERVICES",
    ),
    "Услуга недоступна": (
        409,
        "SERVICE_UNAVAILABLE",
    ),
    "Бронирование не найдено": (
        404,
        "BOOKING_NOT_FOUND",
    ),
    "Бронирование не ожидает оплаты": (
        409,
        "BOOKING_NOT_PENDING",
    ),
    "Невозможно отменить бронирование": (
        409,
        "BOOKING_CANCEL_CONFLICT",
    ),
    "Недопустимый переход статуса": (
        409,
        "INVALID_STATUS_TRANSITION",
    ),
    "Бронирование не оплачено": (
        409,
        "BOOKING_NOT_PAID",
    ),
    "Необходимо вернуть оплату": (
        409,
        "REFUND_REQUIRED",
    ),
    "Возврат невозможен": (
        409,
        "REFUND_CONFLICT",
    ),
    "Сумма платежа не соответствует стоимости": (
        409,
        "INVALID_PAYMENT_AMOUNT",
    ),
    "Изменять можно только бронирования без начатой оплаты": (
        409,
        "BOOKING_RESCHEDULE_CONFLICT",
    ),
    "Не указано новое время бронирования": (
        422,
        "BOOKING_TIME_REQUIRED",
    ),
    "Тарифная ставка не найдена": (
        409,
        "TARIFF_RATE_NOT_FOUND",
    ),
    "Помещение изменилось, повторите операцию": (
        409,
        "BOOKING_CONCURRENT_UPDATE",
    ),
}

HTTP_ERRORS = {
    400: ("BAD_REQUEST", "Некорректный запрос"),
    401: ("UNAUTHORIZED", "Необходима авторизация"),
    403: ("FORBIDDEN", "Недостаточно прав"),
    404: ("NOT_FOUND", "Ресурс не найден"),
    405: ("METHOD_NOT_ALLOWED", "Метод не поддерживается"),
    409: ("CONFLICT", "Конфликт данных"),
    422: ("VALIDATION_ERROR", "Некорректные входные данные"),
    500: ("INTERNAL_ERROR", "Внутренняя ошибка сервера"),
    503: ("SERVICE_UNAVAILABLE", "Сервис недоступен"),
}


VALIDATION_MESSAGES = {
    "missing": "Обязательное поле отсутствует",
    "int_parsing": "Ожидается целое число",
    "int_type": "Ожидается целое число",
    "float_parsing": "Ожидается число",
    "decimal_parsing": "Некорректное десятичное число",
    "string_type": "Ожидается строка",
    "string_too_short": "Слишком короткая строка",
    "string_too_long": "Слишком длинная строка",
    "greater_than": "Значение слишком маленькое",
    "greater_than_equal": "Значение меньше допустимого",
    "less_than": "Значение слишком большое",
    "less_than_equal": "Значение больше допустимого",
    "literal_error": "Недопустимое значение",
    "datetime_parsing": "Некорректная дата или время",
    "datetime_from_date_parsing": "Некорректная дата или время",
    "timezone_aware": "Необходимо указать часовой пояс",
    "extra_forbidden": "Передано неизвестное поле",
    "json_invalid": "Некорректный формат JSON",
    "value_error": "Некорректное значение",
}

def error_response(
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    error = ErrorResponse(
        code=code,
        message=message,
    )

    return JSONResponse(
        status_code=status_code,
        content=error.model_dump(),
        headers=headers,
    )

async def database_exception_handler(
    request: Request,
    exc: psycopg.Error,
) -> JSONResponse:
    if isinstance(
        exc,
        (
            psycopg.errors.RaiseException,
            psycopg.errors.NoDataFound,
            psycopg.errors.InvalidParameterValue,
            psycopg.errors.SerializationFailure,
        ),
    ):
        db_message = exc.diag.message_primary

        if db_message in DATABASE_BUSINESS_ERRORS:
            status_code, code = DATABASE_BUSINESS_ERRORS[db_message]
            message = db_message
        else:
            status_code = 500
            code = "DATABASE_ERROR"
            message = "Внутренняя ошибка базы данных"

    elif isinstance(exc, psycopg.errors.UniqueViolation):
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

        if exc.diag.constraint_name == "maintenance_blocks_no_overlap":
            code = "MAINTENANCE_CONFLICT"
            message = "Помещение уже заблокировано на этот период"

        elif exc.diag.constraint_name == "bookings_no_overlap":
            code = "BOOKING_CONFLICT"
            message = "Помещение уже забронировано на этот период"

        elif exc.diag.constraint_name == "tariff_rates_no_overlap":
            code = "TARIFF_RATE_CONFLICT"
            message = "Периоды действия тарифных ставок пересекаются"

        else:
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

    if status_code >= 500:
        logger.error(
            "Database error: method=%s route=%s type=%s sqlstate=%s",
            request.method,
            getattr(request.scope.get("route"), "path", "unknown"),
            type(exc).__name__,
            exc.sqlstate,
        )

    return error_response(
        status_code=status_code,
        code=code,
        message=message,
    )

async def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    code, default_message = HTTP_ERRORS.get(
        exc.status_code,
        ("HTTP_ERROR", "Ошибка HTTP-запроса"),
    )

    message = default_message

    if (
        exc.status_code < 500
        and isinstance(exc.detail, str)
        and exc.detail not in {
            "Not Found",
            "Method Not Allowed",
            "Unauthorized",
            "Forbidden",
        }
    ):
        message = exc.detail

    return error_response(
        status_code=exc.status_code,
        code=code,
        message=message,
        headers=dict(exc.headers or {}),
    )

async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors = exc.errors()

    message = "Некорректные входные данные"

    if errors:
        error = errors[0]

        error_type = error.get("type", "")

        description = VALIDATION_MESSAGES.get(
            error_type,
            "Некорректное значение",
        )

        location = error.get("loc", ())

        fields = [
            str(part)
            for part in location
            if part not in {"body", "query", "path", "header", "cookie"}
        ]

        if fields and error_type not in {"json_invalid", "extra_forbidden"}:
            field = ".".join(fields)
            message = f"Поле '{field}': {description}"
        else:
            message = description

    return error_response(
        status_code=422,
        code="VALIDATION_ERROR",
        message=message,
    )

async def unexpected_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    logger.error(
        "Unexpected error: method=%s route=%s type=%s",
        request.method,
        getattr(request.scope.get("route"), "path", "unknown"),
        type(exc).__name__,
    )

    return error_response(
        status_code=500,
        code="INTERNAL_ERROR",
        message="Внутренняя ошибка сервера",
    )

def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(
        psycopg.Error,
        database_exception_handler,
    )

    app.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler,
    )

    app.add_exception_handler(
        RequestValidationError,
        validation_exception_handler,
    )

    app.add_exception_handler(
        Exception,
        unexpected_exception_handler,
    )