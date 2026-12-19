from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    code: str = Field(
        description="Машинный код ошибки",
        examples=["BOOKING_CONFLICT"],
    )

    message: str = Field(
        description="Описание ошибки",
        examples=["Помещение уже забронировано на этот период"],
    )