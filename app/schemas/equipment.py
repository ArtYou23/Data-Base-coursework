from pydantic import BaseModel, ConfigDict, Field, model_validator


class EquipmentCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=20)


class EquipmentUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(default=None, min_length=1, max_length=100)
    unit: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("Необходимо указать хотя бы одно поле")

        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError("Поле не может быть null")

        return self


class EquipmentResponse(EquipmentCreate):
    id: int