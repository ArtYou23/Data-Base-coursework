from typing import Annotated

from fastapi import APIRouter, Query

from app.schemas.reports import (
    CashFlowResponse,
    MonthlyBookingsResponse,
    MonthlyFilters,
    OccupancyResponse,
    PeriodFilters,
    RoomBookingsResponse,
)
from app.services import reports as service


router = APIRouter(prefix="/reports", tags=["Аналитические отчёты"])


@router.get(
    "/occupancy",
    response_model=list[OccupancyResponse],
    summary="Загрузка помещений",
    description=(
        "Подтверждённые и завершённые брони активных комнат, "
        "занятые часы и доля общего времени периода. "
        "Границы периода полуоткрытые, в ISO 8601 с часовым поясом. "
        "По умолчанию используются ближайшие 168 часов. "
        "При указании одной границы вторая определяется через 168 часов."
    ),
)
def get_occupancy(filters: Annotated[PeriodFilters, Query()]):
    return service.get_occupancy(filters)


@router.get(
    "/room-bookings",
    response_model=list[RoomBookingsResponse],
    summary="Количество броней по помещениям",
    description=(
        "Считает брони без отмен по времени начала в указанном периоде. "
        "Дата окончания периода исключительная. Без дат используется отчёт за всё время."
    ),
)
def get_room_bookings(filters: Annotated[PeriodFilters, Query()]):
    return service.get_room_bookings(filters)


@router.get(
    "/bookings",
    response_model=list[MonthlyBookingsResponse],
    summary="Бронирования и отмены по филиалам за месяц",
    description="Помесячный отчёт. Границы фильтра задаются первыми днями месяцев.",
)
def get_monthly_bookings(filters: Annotated[MonthlyFilters, Query()]):
    return service.get_monthly_bookings(filters)


@router.get(
    "/cash-flow",
    response_model=list[CashFlowResponse],
    summary="Денежный поток по филиалам",
    description=(
        "Списания, возвраты и чистый денежный поток за текущий и пять предыдущих месяцев "
        "по данным последнего обновления материализованного представления. "
        "Границы фильтра задаются первыми днями месяцев."
    ),
)
def get_cash_flow(filters: Annotated[MonthlyFilters, Query()]):
    return service.get_cash_flow(filters)
