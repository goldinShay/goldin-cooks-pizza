import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.enums.drinks_enum import DrinksEnum
from app.enums.order_status_enum import OrderStatEnum
from app.enums.payment_status_enum import PaymentStatusEnum
from app.enums.pizza_type_enum import PizzaTypeEnum
from app.enums.toppings_enum import ToppingsEnum


# ---------- What the customer SENDS ----------

class OrderItemCreate(BaseModel):
    pizza_type: PizzaTypeEnum
    topping_1: ToppingsEnum = ToppingsEnum.NONE
    topping_2: ToppingsEnum = ToppingsEnum.NONE
    quantity: int = Field(default=1, ge=1, le=10)


class DrinkItemCreate(BaseModel):
    drink: DrinksEnum
    quantity: int = Field(default=1, ge=1, le=20)


class OrderCreate(BaseModel):
    items: List[OrderItemCreate] = Field(default_factory=list, max_length=20)
    drinks: List[DrinkItemCreate] = Field(default_factory=list, max_length=20)
    pickup_time: Optional[datetime] = None
    notes: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def needs_something_to_buy(self):
        if not self.items and not self.drinks:
            raise ValueError("An order needs at least one pizza or one drink")
        return self


# ---------- What a worker SENDS ----------

class OrderStatusUpdate(BaseModel):
    status: OrderStatEnum


# ---------- What the API SENDS BACK ----------

class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    pizza_type: PizzaTypeEnum
    topping_1: ToppingsEnum
    topping_2: ToppingsEnum
    quantity: int
    unit_price: Decimal
    vat_rate: Decimal


class OrderDrinkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drink: DrinksEnum
    quantity: int
    unit_price: Decimal
    vat_rate: Decimal


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    status: OrderStatEnum
    payment_status: PaymentStatusEnum
    pickup_time: Optional[datetime] = None
    total_amount: Decimal
    vat_amount: Decimal
    notes: Optional[str] = None
    created_at: datetime
    items: List[OrderItemRead]
    drinks: List[OrderDrinkRead]


# ---------- The live price preview ----------

class PreviewLine(BaseModel):
    description: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderPreview(BaseModel):
    lines: List[PreviewLine]
    total_amount: Decimal
    vat_amount: Decimal
    staff_discount_applied: bool


# ---------- The status history of an order (staff only) ----------

class StatusLogRead(BaseModel):
    from_status: str
    to_status: str
    changed_at: datetime
    changed_by: Optional[str] = None