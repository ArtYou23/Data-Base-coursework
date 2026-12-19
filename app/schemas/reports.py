from datetime import date
from decimal import Decimal
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class BranchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: int | None = Field(default=None, gt=0)


class PeriodFilters(BranchFilters):
    date_from: AwareDatetime | None = None
    date_to: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_period(self) -> Self:
        if self.date_from is not None and self.date_to is not None:
            if self.date_from >= self.date_to:
                raise ValueError("Конец периода должен быть позже начала")
        return self


class MonthlyFilters(BranchFilters):
    date_from: date | None = Field(default=None, description="Первый день начального месяца")
    date_to: date | None = Field(default=None, description="Первый день месяца после последнего включённого")

    @model_validator(mode="after")
    def validate_months(self) -> Self:
        for boundary in (self.date_from, self.date_to):
            if boundary is not None and boundary.day != 1:
                raise ValueError("Границы помесячного отчёта должны быть первым днём месяца")
        if self.date_from is not None and self.date_to is not None:
            if self.date_from >= self.date_to:
                raise ValueError("Конец периода должен быть позже начала")
        return self


class RoomBookingsResponse(BaseModel):
    branch_id: int
    branch: str
    room_id: int
    room: str
    booking_count: int


class OccupancyResponse(RoomBookingsResponse):
    date_from: AwareDatetime
    date_to: AwareDatetime
    period_hours: Decimal
    booked_hours: Decimal
    occupancy_pct: Decimal


class MonthlyBookingsResponse(BaseModel):
    branch_id: int
    branch: str
    booking_month: date
    total_bookings: int
    pending_bookings: int
    confirmed_bookings: int
    completed_bookings: int
    cancelled_bookings: int
    cancellation_pct: Decimal


class CashFlowResponse(BaseModel):
    branch_id: int
    branch: str
    payment_month: date
    charges: Decimal
    refunds: Decimal
    net_cash: Decimal
    net_cash_to_date: Decimal
    change_vs_previous_month: Decimal | None
