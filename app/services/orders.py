"""The business logic of an order, shared by the JSON API and the web pages."""
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.enums.order_status_enum import OrderStatEnum
from app.enums.payment_status_enum import PaymentStatusEnum
from app.enums.role_enum import RoleEnum
from app.enums.toppings_enum import ToppingsEnum
from app.models.order import Order, OrderItem
from app.models.order_drink import OrderDrink
from app.models.order_status_log import OrderStatusLog
from app.models.user import User
from app.schemas.order import DrinkItemCreate, OrderCreate, OrderItemCreate
from app.services.menu import display_name
from app.services.shop import ensure_accepting
from app.services.pricing import (
    STAFF_ROLES,
    drink_unit_price,
    load_prices,
    pizza_unit_price,
    vat_part,
)

SHOP_TZ = ZoneInfo("Europe/Amsterdam")

# The order in which an order moves through the kitchen
STATUS_FLOW = [
    OrderStatEnum.RECEIVED,
    OrderStatEnum.IN_PROGRESS,
    OrderStatEnum.READY,
    OrderStatEnum.CLOSED,
]


@dataclass
class PricedPizza:
    request: OrderItemCreate
    unit_price: Decimal
    vat_rate: Decimal

    @property
    def quantity(self) -> int:
        return self.request.quantity

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity

    @property
    def description(self) -> str:
        parts = [display_name(self.request.pizza_type.value)]
        for topping in (self.request.topping_1, self.request.topping_2):
            if topping != ToppingsEnum.NONE:
                parts.append(display_name(topping.value))
        return " + ".join(parts)


@dataclass
class PricedDrink:
    request: DrinkItemCreate
    unit_price: Decimal
    vat_rate: Decimal

    @property
    def quantity(self) -> int:
        return self.request.quantity

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity

    @property
    def description(self) -> str:
        return display_name(self.request.drink.value)


@dataclass
class PricedOrder:
    pizzas: List[PricedPizza]
    drinks: List[PricedDrink]
    staff_discount_applied: bool

    @property
    def lines(self) -> list:
        return [*self.pizzas, *self.drinks]

    @property
    def total(self) -> Decimal:
        return sum((line.line_total for line in self.lines), Decimal("0.00"))

    @property
    def vat(self) -> Decimal:
        return sum(
            (vat_part(line.line_total, line.vat_rate) for line in self.lines),
            Decimal("0.00"),
        )


def price_order(db: Session, role: RoleEnum, payload: OrderCreate) -> PricedOrder:
    """Prices a basket. Used for the live preview AND for the real order,
    so the two can never disagree."""
    prices = load_prices(db)

    pizzas = []
    for item in payload.items:
        unit, rate = pizza_unit_price(
            prices, item.pizza_type, item.topping_1, item.topping_2, role
        )
        pizzas.append(PricedPizza(item, unit, rate))

    drinks = []
    for drink in payload.drinks:
        unit, rate = drink_unit_price(prices, drink.drink, role)
        drinks.append(PricedDrink(drink, unit, rate))

    return PricedOrder(pizzas, drinks, staff_discount_applied=role in STAFF_ROLES)


def new_order_number(db: Session) -> str:
    """Readable and unique, e.g. P-20261116-4F9A."""
    today = datetime.now(SHOP_TZ).strftime("%Y%m%d")
    while True:
        number = f"P-{today}-{secrets.token_hex(2).upper()}"
        if not db.query(Order).filter(Order.order_number == number).first():
            return number


def check_pickup_time(pickup_time: Optional[datetime]) -> Optional[datetime]:
    """A pickup time must be in the future. No time zone given = shop time."""
    if pickup_time is None:
        return None
    if pickup_time.tzinfo is None:
        pickup_time = pickup_time.replace(tzinfo=SHOP_TZ)
    if pickup_time < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Pickup time is in the past")
    return pickup_time


def create_order(db: Session, user: User, payload: OrderCreate) -> Order:
    ensure_accepting(db)   # nothing is taken while the shop is paused
    priced = price_order(db, user.role, payload)

    order = Order(
        order_number=new_order_number(db),
        user_id=user.id,
        pickup_time=check_pickup_time(payload.pickup_time),
        notes=payload.notes,
        total_amount=priced.total,
        vat_amount=priced.vat,
    )

    for pizza in priced.pizzas:
        order.items.append(
            OrderItem(
                pizza_type=pizza.request.pizza_type,
                topping_1=pizza.request.topping_1,
                topping_2=pizza.request.topping_2,
                quantity=pizza.quantity,
                unit_price=pizza.unit_price,
                vat_rate=pizza.vat_rate,
            )
        )

    for drink in priced.drinks:
        order.drinks.append(
            OrderDrink(
                drink=drink.request.drink,
                quantity=drink.quantity,
                unit_price=drink.unit_price,
                vat_rate=drink.vat_rate,
            )
        )

    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def change_status(db: Session, order: Order, new_status: OrderStatEnum, actor: User) -> Order:
    """The ONE place where an order's status changes (API and kitchen page).

    Rules: the kitchen only works on paid orders, and workers can only move an
    order forward. Admins may correct anything.

    Every change is written to the status log: who, when, from what to what.
    """
    is_admin = actor.role == RoleEnum.ADMIN

    if order.payment_status != PaymentStatusEnum.PAID and not is_admin:
        raise HTTPException(status_code=400, detail="This order is not paid yet")

    moving_back = STATUS_FLOW.index(new_status) <= STATUS_FLOW.index(order.status)
    if moving_back and not is_admin:
        raise HTTPException(status_code=400, detail="Status can only move forward")

    db.add(
        OrderStatusLog(
            order_id=order.id,
            from_status=order.status.value,
            to_status=new_status.value,
            changed_by_id=actor.id,
        )
    )
    order.status = new_status
    db.commit()
    db.refresh(order)
    return order


def short_name(user: Optional[User]) -> str:
    """Wim Worker -> 'Wim W.'  (for the kitchen board)"""
    if user is None:
        return "someone"
    return f"{user.first_name} {user.last_name[:1]}."


def full_name(user: Optional[User]) -> Optional[str]:
    if user is None:
        return None
    return f"{user.first_name} {user.last_name}"


def who_did(order: Order, status: OrderStatEnum) -> Optional[str]:
    """Who moved this order INTO the given status (the latest time it happened)."""
    for entry in reversed(order.status_log):
        if entry.to_status == status.value and entry.changed_by is not None:
            return short_name(entry.changed_by)
    return None