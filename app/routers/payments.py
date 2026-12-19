from app.dependencies import AdminId, CurrentUserId
from typing import Literal

from fastapi import APIRouter, Path, Query, status

from app.dependencies import CurrentUserId
from app.schemas.payments import PaymentCreate, PaymentResponse
from app.services import payments as service


router = APIRouter(
    prefix="/payments",
    tags=["Платежи"],
)


@router.post(
    "",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Подтвердить оплату бронирования",
)
def confirm_payment(
    data: PaymentCreate,
    user_id: AdminId,
):
    return service.confirm_payment(
        booking_id=data.booking_id,
        user_id=user_id,
    )


@router.get(
    "",
    response_model=list[PaymentResponse],
    summary="Получить список платежей",
)
def get_payments(
    user_id: CurrentUserId,
    booking_id: int | None = Query(default=None, gt=0),
    operation_type: Literal["charge", "refund"] | None = None,
    status: Literal["pending", "succeeded", "failed"] | None = None,
    sort_by: Literal[
        "id",
        "amount",
        "created_at",
        "booking_id",
    ] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return service.get_payments(
        user_id=user_id,
        booking_id=booking_id,
        operation_type=operation_type,
        status=status,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{payment_id}",
    response_model=PaymentResponse,
    summary="Получить платёж по ID",
)
def get_payment_by_id(
    user_id: CurrentUserId,
    payment_id: int = Path(gt=0),
):
    return service.get_payment_by_id(
        payment_id=payment_id,
        user_id=user_id,
    )