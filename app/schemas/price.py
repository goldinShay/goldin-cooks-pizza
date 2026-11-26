import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.enums.price_kind_enum import PriceKindEnum


class PriceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: PriceKindEnum
    code: str
    price: Decimal      # includes VAT
    vat_rate: Decimal
    is_active: bool


class PriceUpdate(BaseModel):
    price: Decimal = Field(ge=0, le=250, decimal_places=2)
    is_active: bool