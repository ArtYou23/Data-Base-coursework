import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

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