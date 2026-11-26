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
from app.models.order_status_log import OrderStatusLog
from app.models.user import User
from app.roles import require_worker
from app.schemas.order import (
    OrderCreate,
    OrderPreview,
    OrderRead,
    OrderStatusUpdate,
    PreviewLine,
    StatusLogRead,
)
from app.services.orders import change_status, full_name
from app.services.orders import create_order as create_order_for_user
from app.services.orders import price_order

router = APIRouter(prefix="/orders", tags=["orders"])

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
    return change_status(db, order, payload.status, worker)


@router.get("/{order_id}/history", response_model=List[StatusLogRead])
def order_history(
        order_id: uuid.UUID,
        db: Session = Depends(get_db),
        worker: User = Depends(require_worker),
):
    """Who changed this order's status, and when. Staff only."""
    order = (
        db.query(Order)
        .options(selectinload(Order.status_log).selectinload(OrderStatusLog.changed_by))
        .filter(Order.id == order_id)
        .first()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return [
        StatusLogRead(
            from_status=entry.from_status,
            to_status=entry.to_status,
            changed_at=entry.changed_at,
            changed_by=full_name(entry.changed_by),
        )
        for entry in order.status_log
    ]