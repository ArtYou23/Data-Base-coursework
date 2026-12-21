from typing import Literal
from fastapi import APIRouter, HTTPException, Path, Query, status
from pydantic import AwareDatetime

from app.dependencies import AdminId, BookingUser, ClientId
from app.schemas.bookings import (
    BookingCreate,
    BookingResponse,
    BookingServiceResponse,
    BookingUpdate,
)
from app.schemas.payments import PaymentResponse
from app.schemas.errors import ErrorResponse
from app.services import bookings as service
from app.services import payments as payment_service


router = APIRouter(
    prefix="/bookings",
    tags=["Бронирования"],
)


def check_booking_access(user: dict, booking: dict) -> None:
    if user["role"] == "admin":
        return

    if booking["user_id"] != user["id"]:
        raise HTTPException(
            status_code=403,
            detail="Нет доступа к бронированию",
        )


@router.post(
    "",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать бронирование",
)
def create_booking(
    data: BookingCreate,
    user_id: ClientId,
):
    return service.create_booking(data, user_id)


@router.get(
    "",
    response_model=list[BookingResponse],
    summary="Получить список бронирований",
)
def get_bookings(
    user: BookingUser,
    user_id: int | None = Query(default=None, gt=0),
    room_id: int | None = Query(default=None, gt=0),
    status: Literal[
        "pending",
        "confirmed",
        "cancelled",
        "completed",
    ] | None = None,
    date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
    sort_by: Literal[
        "id",
        "starts_at",
        "ends_at",
        "total_amount",
        "created_at",
        "status",
    ] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if user["role"] == "client":
        if user_id is not None and user_id != user["id"]:
            raise HTTPException(
                status_code=403,
                detail="Нет доступа к чужим бронированиям",
            )

        user_id = user["id"]

    return service.get_bookings(
        user_id=user_id,
        room_id=room_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{booking_id}",
    response_model=BookingResponse,
    summary="Получить бронирование по ID",
)
def get_booking_by_id(
    user: BookingUser,
    booking_id: int = Path(gt=0),
):
    booking = service.get_booking_by_id(booking_id)

    check_booking_access(user, booking)

    return booking


@router.get(
    "/{booking_id}/services",
    response_model=list[BookingServiceResponse],
    summary="Получить услуги бронирования",
)
def get_booking_services(
    user: BookingUser,
    booking_id: int = Path(gt=0),
):
    booking = service.get_booking_by_id(booking_id)

    check_booking_access(user, booking)

    return service.get_booking_services(booking_id)


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingResponse,
    summary="Отменить бронирование",
)
def cancel_booking(
    user: BookingUser,
    booking_id: int = Path(gt=0),
):
    return payment_service.cancel_booking(
        booking_id=booking_id,
        user_id=user["id"],
    )


@router.post(
    "/{booking_id}/complete",
    response_model=BookingResponse,
    summary="Завершить бронирование",
)
def complete_booking(
    user_id: AdminId,
    booking_id: int = Path(gt=0),
):
    return payment_service.complete_booking(
        booking_id=booking_id,
        user_id=user_id,
    )


@router.get(
    "/{booking_id}/payments",
    response_model=list[PaymentResponse],
    summary="Получить историю платежей бронирования",
)
def get_booking_payments(
    user: BookingUser,
    booking_id: int = Path(gt=0),
):
    return payment_service.get_booking_payments(
        booking_id=booking_id,
        user_id=user["id"],
    )

@router.patch(
    "/{booking_id}",
    response_model=BookingResponse,
    summary="Изменить интервал бронирования",
    description=(
        "Перенос неоплаченного бронирования с автоматическим "
        "пересчётом стоимости. Доступно владельцу бронирования "
        "и администратору."
    ),
    responses={
        404: {
            "model": ErrorResponse,
            "description": "Бронирование не найдено",
        },
        409: {
            "model": ErrorResponse,
            "description": (
                "Конфликт с другим бронированием, техническим "
                "обслуживанием или текущим состоянием бронирования"
            ),
        },
    },
)

def reschedule_booking(
    data: BookingUpdate,
    user: BookingUser,
    booking_id: int = Path(gt=0),
):
    return service.reschedule_booking(
        booking_id=booking_id,
        data=data,
        user=user,
    )