import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_user
from app.database import get_db
from app.enums.order_status_enum import OrderStatEnum
from app.enums.payment_status_enum import PaymentStatusEnum
from app.enums.role_enum import RoleEnum
from app.models.order import Order
from app.models.user import User
from app.roles import require_worker
from app.schemas.order import (
    OrderCreate,
    OrderPreview,
    OrderRead,
    OrderStatusUpdate,
    PreviewLine,
)
from app.services.orders import create_order as create_order_for_user
from app.services.orders import price_order

router = APIRouter(prefix="/orders", tags=["orders"])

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


@router.post("/preview", response_model=OrderPreview)
def preview_order(
        payload: OrderCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    """What would this basket cost? Nothing is saved.

    Uses exactly the same pricing as a real order, including the staff discount.
    """
    priced = price_order(db, current_user.role, payload)
    return OrderPreview(
        lines=[
            PreviewLine(
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                line_total=line.line_total,
            )
            for line in priced.lines
        ],
        total_amount=priced.total,
        vat_amount=priced.vat,
        staff_discount_applied=priced.staff_discount_applied,
    )


@router.post("", response_model=OrderRead, status_code=201)
def create_order(
        payload: OrderCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    return create_order_for_user(db, current_user, payload)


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
    """The kitchen queue: PAID orders only, so nobody starts on an unpaid pizza."""
    query = (
        db.query(Order)
        .options(*_with_lines())
        .filter(Order.payment_status == PaymentStatusEnum.PAID)
    )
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
    is_admin = worker.role == RoleEnum.ADMIN

    # The kitchen only works on paid orders (admins may correct anything)
    if order.payment_status != PaymentStatusEnum.PAID and not is_admin:
        raise HTTPException(status_code=400, detail="This order is not paid yet")

    # Workers may only move an order forward; admins may correct mistakes.
    moving_back = STATUS_FLOW.index(payload.status) <= STATUS_FLOW.index(order.status)
    if moving_back and not is_admin:
        raise HTTPException(status_code=400, detail="Status can only move forward")

    order.status = payload.status
    db.commit()
    db.refresh(order)
    return order