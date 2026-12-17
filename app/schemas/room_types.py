from pydantic import BaseModel, ConfigDict, Field, model_validator


class RoomTypeCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=80)
    description: str | None = None


class RoomTypeUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("Необходимо указать хотя бы одно поле")

        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Название не может быть null")

        return self


class RoomTypeResponse(RoomTypeCreate):
    id: int