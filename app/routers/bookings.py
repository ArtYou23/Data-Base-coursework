from app.schemas.payments import PaymentResponse
from app.services import payments as payment_service
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import AwareDatetime

from app.schemas.bookings import (
    BookingCreate,
    BookingResponse,
    BookingServiceResponse,
)
from app.services import bookings as service


router = APIRouter(
    prefix="/bookings",
    tags=["Бронирования"],
)


def get_current_user_id() -> int:
    raise HTTPException(
        status_code=401,
        detail="Необходима авторизация",
    )


CurrentUserId = Annotated[int, Depends(get_current_user_id)]


@router.post(
    "",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать бронирование",
)
def create_booking(
    data: BookingCreate,
    user_id: CurrentUserId,
):
    return service.create_booking(data, user_id)


@router.get(
    "",
    response_model=list[BookingResponse],
    summary="Получить список своих бронирований",
)
def get_bookings(
    user_id: CurrentUserId,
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
    user_id: CurrentUserId,
    booking_id: int = Path(gt=0),
):
    booking = service.get_booking_by_id(booking_id)

    if booking["user_id"] != user_id:
        raise HTTPException(
            status_code=403,
            detail="Нет доступа к бронированию",
        )

    return booking


@router.get(
    "/{booking_id}/services",
    response_model=list[BookingServiceResponse],
    summary="Получить услуги бронирования",
)
def get_booking_services(
    user_id: CurrentUserId,
    booking_id: int = Path(gt=0),
):
    booking = service.get_booking_by_id(booking_id)

    if booking["user_id"] != user_id:
        raise HTTPException(
            status_code=403,
            detail="Нет доступа к бронированию",
        )

    return service.get_booking_services(booking_id)

@router.post(
    "/{booking_id}/cancel",
    response_model=BookingResponse,
    summary="Отменить бронирование",
)
def cancel_booking(
    user_id: CurrentUserId,
    booking_id: int = Path(gt=0),
):
    return payment_service.cancel_booking(
        booking_id=booking_id,
        user_id=user_id,
    )


@router.post(
    "/{booking_id}/complete",
    response_model=BookingResponse,
    summary="Завершить бронирование",
)
def complete_booking(
    user_id: CurrentUserId,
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
    user_id: CurrentUserId,
    booking_id: int = Path(gt=0),
):
    return payment_service.get_booking_payments(
        booking_id=booking_id,
        user_id=user_id,
    )