from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime
from pydantic import BaseModel, ConfigDict, Field, model_validator


class RoomBase(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    branch_id: int = Field(gt=0)
    room_type_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)
    capacity: int = Field(gt=0)

    base_hourly_price: Decimal = Field(
        gt=0,
        max_digits=10,
        decimal_places=2,
    )


class RoomCreate(RoomBase):
    pass


class RoomResponse(RoomBase):
    id: int
    status: Literal["active", "inactive"]


class RoomUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    branch_id: int | None = Field(default=None, gt=0)
    room_type_id: int | None = Field(default=None, gt=0)

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    capacity: int | None = Field(default=None, gt=0)

    base_hourly_price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )

    status: Literal["active", "inactive"] | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("Необходимо указать хотя бы одно поле")

        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError("Поле не может быть null")

        return self


class RoomEquipmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(gt=0)


class RoomEquipmentResponse(BaseModel):
    room_id: int
    equipment_id: int
    name: str
    unit: str
    quantity: int

class AvailableRoomResponse(RoomResponse):
    starts_at: AwareDatetime
    ends_at: AwareDatetime