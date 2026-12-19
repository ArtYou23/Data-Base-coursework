from decimal import Decimal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


class TariffCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=100)
    min_duration_minutes: int = Field(gt=0)
    is_active: bool = True


class TariffResponse(TariffCreate):
    id: int


class TariffUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    min_duration_minutes: int | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("Необходимо указать хотя бы одно поле")

        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError("Поле не может быть null")

        return self


class TariffRateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid_from: AwareDatetime
    valid_until: AwareDatetime | None = None

    price_multiplier: Decimal = Field(
        gt=0,
        max_digits=8,
        decimal_places=3,
    )

    @model_validator(mode="after")
    def validate_period(self):
        if (
            self.valid_until is not None
            and self.valid_until <= self.valid_from
        ):
            raise ValueError(
                "Дата окончания должна быть позже даты начала"
            )

        return self


class TariffRateResponse(TariffRateCreate):
    id: int
    tariff_id: int


class TariffRateClose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid_until: AwareDatetime