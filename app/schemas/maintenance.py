from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


class MaintenanceCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    room_id: int = Field(gt=0)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    reason: str = Field(min_length=1, max_length=255)

    @model_validator(mode="after")
    def validate_period(self):
        if self.ends_at <= self.starts_at:
            raise ValueError(
                "Окончание обслуживания должно быть позже начала"
            )

        return self


class MaintenanceResponse(MaintenanceCreate):
    id: int


class MaintenanceUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None

    reason: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    @model_validator(mode="after")
    def validate_update(self):
        data = self.model_dump(exclude_unset=True)

        if not data:
            raise ValueError(
                "Необходимо указать хотя бы одно поле"
            )

        if None in data.values():
            raise ValueError("Поле не может быть null")

        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValueError(
                "Окончание обслуживания должно быть позже начала"
            )

        return self