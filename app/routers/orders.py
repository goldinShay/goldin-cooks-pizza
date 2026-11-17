import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_user
from app.database import get_db
from app.enums.order_status_enum import OrderStatEnum
from app.enums.role_enum import RoleEnum
from app.models.order import Order, OrderItem
from app.models.order_drink import OrderDrink
from app.models.user import User
from app.roles import require_worker
from app.schemas.order import OrderCreate, OrderRead, OrderStatusUpdate
from app.services.pricing import (
    drink_unit_price,
    load_prices,
    pizza_unit_price,
    vat_part,
)

router = APIRouter(prefix="/orders", tags=["orders"])

SHOP_TZ = ZoneInfo("Europe/Amsterdam")

# The order in which an order moves through the kitchen
STATUS_FLOW = [
    OrderStatEnum.RECEIVED,
    OrderStatEnum.IN_PROGRESS,
    OrderStatEnum.READY,
    OrderStatEnum.CLOSED,
]


def _with_lines():
    """Load items and drinks together with the orders (avoids many small queries)."""
    return (selectinload(Order.items), selectinload(Order.drinks))


def _new_order_number(db: Session) -> str:
    """Readable and unique, e.g. P-20261116-4F9A."""
    today = datetime.now(SHOP_TZ).strftime("%Y%m%d")
    while True:
        number = f"P-{today}-{secrets.token_hex(2).upper()}"
        if not db.query(Order).filter(Order.order_number == number).first():
            return number


def _check_pickup_time(pickup_time: Optional[datetime]) -> Optional[datetime]:
    """A pickup time must be in the future. No time zone given = shop time."""
    if pickup_time is None:
        return None
    if pickup_time.tzinfo is None:
        pickup_time = pickup_time.replace(tzinfo=SHOP_TZ)
    if pickup_time < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Pickup time is in the past")
    return pickup_time


def _get_order_or_404(db: Session, order_id: uuid.UUID) -> Order:
    order = (
        db.query(Order)
        .options(*_with_lines())
        .filter(Order.id == order_id)
        .first()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("", response_model=OrderRead, status_code=201)
def create_order(
        payload: OrderCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    prices = load_prices(db)
    role = current_user.role

    order = Order(
        order_number=_new_order_number(db),
        user_id=current_user.id,
        pickup_time=_check_pickup_time(payload.pickup_time),
        notes=payload.notes,
    )

    total = Decimal("0.00")
    vat = Decimal("0.00")

    for item in payload.items:
        unit, rate = pizza_unit_price(
            prices, item.pizza_type, item.topping_1, item.topping_2, role
        )
        order.items.append(
            OrderItem(
                pizza_type=item.pizza_type,
                topping_1=item.topping_1,
                topping_2=item.topping_2,
                quantity=item.quantity,
                unit_price=unit,
                vat_rate=rate,
            )
        )
        line_total = unit * item.quantity
        total += line_total
        vat += vat_part(line_total, rate)

    for drink in payload.drinks:
        unit, rate = drink_unit_price(prices, drink.drink, role)
        order.drinks.append(
            OrderDrink(
                drink=drink.drink,
                quantity=drink.quantity,
                unit_price=unit,
                vat_rate=rate,
            )
        )
        line_total = unit * drink.quantity
        total += line_total
        vat += vat_part(line_total, rate)

    order.total_amount = total
    order.vat_amount = vat

    db.add(order)
    db.commit()
    db.refresh(order)
    return order


@router.get("/me", response_model=List[OrderRead])
def my_orders(
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    return (
        db.query(Order)
        .options(*_with_lines())
        .filter(Order.user_id == current_user.id)
        .order_by(Order.created_at.desc())
        .all()
    )


@router.get("", response_model=List[OrderRead])
def all_orders(
        status: Optional[OrderStatEnum] = None,
        db: Session = Depends(get_db),
        worker: User = Depends(require_worker),
):
    query = db.query(Order).options(*_with_lines())
    if status is not None:
        query = query.filter(Order.status == status)
    return query.order_by(Order.created_at.desc()).all()


@router.get("/{order_id}", response_model=OrderRead)
def get_order(
        order_id: uuid.UUID,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    order = _get_order_or_404(db, order_id)
    is_staff = current_user.role in (RoleEnum.WORKER, RoleEnum.ADMIN)
    if order.user_id != current_user.id and not is_staff:
        # 404 instead of 403: do not reveal that the order exists
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.patch("/{order_id}/status", response_model=OrderRead)
def update_status(
        order_id: uuid.UUID,
        payload: OrderStatusUpdate,
        db: Session = Depends(get_db),
        worker: User = Depends(require_worker),
):
    order = _get_order_or_404(db, order_id)

    # Workers may only move an order forward; admins may correct mistakes.
    moving_back = STATUS_FLOW.index(payload.status) <= STATUS_FLOW.index(order.status)
    if moving_back and worker.role != RoleEnum.ADMIN:
        raise HTTPException(status_code=400, detail="Status can only move forward")

    order.status = payload.status
    db.commit()
    db.refresh(order)
    return order