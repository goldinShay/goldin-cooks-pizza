from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.enums.drinks_enum import DrinksEnum
from app.enums.pizza_type_enum import PizzaTypeEnum
from app.enums.price_kind_enum import PriceKindEnum
from app.enums.role_enum import RoleEnum
from app.enums.toppings_enum import ToppingsEnum
from app.models.price import Price

STAFF_DISCOUNT = Decimal("0.10")  # 10% off for workers and admins
STAFF_ROLES = {RoleEnum.WORKER, RoleEnum.ADMIN}

CENT = Decimal("0.01")

PriceMap = Dict[Tuple[PriceKindEnum, str], Price]


def load_prices(db: Session) -> PriceMap:
    """Load all ACTIVE prices once per order, as a lookup table."""
    rows = db.query(Price).filter(Price.is_active.is_(True)).all()
    return {(row.kind, row.code): row for row in rows}


def _lookup(prices: PriceMap, kind: PriceKindEnum, code: str) -> Price:
    row = prices.get((kind, code))
    if row is None:
        raise HTTPException(status_code=400, detail=f"'{code}' is not available")
    return row


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _apply_staff_discount(price: Decimal, role: RoleEnum) -> Decimal:
    if role in STAFF_ROLES:
        price = price * (Decimal("1") - STAFF_DISCOUNT)
    return _money(price)


def pizza_unit_price(
        prices: PriceMap,
        pizza_type: PizzaTypeEnum,
        topping_1: ToppingsEnum,
        topping_2: ToppingsEnum,
        role: RoleEnum,
) -> Tuple[Decimal, Decimal]:
    """Returns (price of ONE pizza as charged, its VAT rate)."""
    pizza = _lookup(prices, PriceKindEnum.PIZZA, pizza_type.value)
    price = pizza.price
    for topping in (topping_1, topping_2):
        if topping != ToppingsEnum.NONE:
            price += _lookup(prices, PriceKindEnum.TOPPING, topping.value).price
    return _apply_staff_discount(price, role), pizza.vat_rate


def drink_unit_price(
        prices: PriceMap,
        drink: DrinksEnum,
        role: RoleEnum,
) -> Tuple[Decimal, Decimal]:
    """Returns (price of ONE drink as charged, its VAT rate)."""
    row = _lookup(prices, PriceKindEnum.DRINK, drink.value)
    return _apply_staff_discount(row.price, role), row.vat_rate


def vat_part(gross: Decimal, vat_rate: Decimal) -> Decimal:
    """The VAT contained in a price that already INCLUDES VAT."""
    return _money(gross * vat_rate / (Decimal("1") + vat_rate))