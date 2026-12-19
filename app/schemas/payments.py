from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: int = Field(gt=0)


class PaymentResponse(BaseModel):
    id: int
    booking_id: int
    amount: Decimal
    operation_type: Literal["charge", "refund"]
    status: Literal["pending", "succeeded", "failed"]
    created_at: AwareDatetime