from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class BookingServiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class BookingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: int = Field(gt=0)
    tariff_id: int = Field(gt=0)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    guest_count: int = Field(gt=0)
    services: list[BookingServiceCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_booking(self) -> Self:
        if self.starts_at >= self.ends_at:
            raise ValueError(
                "Время окончания должно быть позже времени начала"
            )

        service_ids = [service.service_id for service in self.services]

        if len(service_ids) != len(set(service_ids)):
            raise ValueError(
                "Услуги в бронировании не должны повторяться"
            )

        return self


class BookingResponse(BaseModel):
    id: int
    user_id: int
    room_id: int
    tariff_rate_id: int
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    guest_count: int
    status: Literal[
        "pending",
        "confirmed",
        "cancelled",
        "completed",
    ]
    base_hourly_price_at_booking: Decimal
    total_amount: Decimal
    created_at: AwareDatetime


class BookingServiceResponse(BaseModel):
    booking_id: int
    service_id: int
    quantity: int
    unit_price_at_booking: Decimal

class BookingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_period(self) -> Self:
        if self.starts_at is None and self.ends_at is None:
            raise ValueError(
                "Необходимо указать новое время бронирования"
            )

        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.starts_at >= self.ends_at
        ):
            raise ValueError(
                "Время окончания должно быть позже времени начала"
            )

        return self