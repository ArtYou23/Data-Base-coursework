from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ServiceCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=120)

    base_price: Decimal = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )

    is_active: bool = True


class ServiceUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(default=None, min_length=1, max_length=120)

    base_price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=2,
    )

    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("Необходимо указать хотя бы одно поле")

        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError("Поле не может быть null")

        return self


class ServiceResponse(ServiceCreate):
    id: int