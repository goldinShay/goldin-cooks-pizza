"""The kitchen queue: paid orders for workers and admins."""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.enums.order_status_enum import OrderStatEnum
from app.enums.payment_status_enum import PaymentStatusEnum
from app.enums.role_enum import RoleEnum
from app.models.order import Order
from app.models.order_status_log import OrderStatusLog
from app.models.user import User
from app.routers.pages import get_optional_user
from app.services.orders import SHOP_TZ, change_status, short_name, who_did
from app.services.shop import get_state, set_state
from app.templating import templates

router = APIRouter(prefix="/kitchen", include_in_schema=False)

STAFF = (RoleEnum.WORKER, RoleEnum.ADMIN)

# What the button on an order card does
NEXT_STEP = {
    OrderStatEnum.RECEIVED: (OrderStatEnum.IN_PROGRESS, "Start preparing"),
    OrderStatEnum.IN_PROGRESS: (OrderStatEnum.READY, "Mark as ready"),
    OrderStatEnum.READY: (OrderStatEnum.CLOSED, "Picked up"),
}

COLUMNS = [
    (OrderStatEnum.RECEIVED, "New"),
    (OrderStatEnum.IN_PROGRESS, "In the oven"),
    (OrderStatEnum.READY, "Ready for pickup"),
]

LATE_AFTER_MINUTES = 20   # a card turns red when an order waits this long
RECENT_LIMIT = 8          # how many picked-up orders stay visible


def _need_staff(user: Optional[User]) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    if user.role not in STAFF:
        raise HTTPException(status_code=403, detail="Not allowed")
    return user


def _card(order: Order, now: datetime) -> dict:
    minutes = int((now - order.created_at).total_seconds() // 60)
    next_status, next_label = NEXT_STEP.get(order.status, (None, None))
    return {
        "order": order,
        "customer": short_name(order.user),
        "started_by": who_did(order, OrderStatEnum.IN_PROGRESS),
        "ready_by": who_did(order, OrderStatEnum.READY),
        "placed": order.created_at.astimezone(SHOP_TZ).strftime("%H:%M"),
        "minutes": minutes,
        "late": order.status != OrderStatEnum.CLOSED and minutes >= LATE_AFTER_MINUTES,
        "next_status": next_status.value if next_status else None,
        "next_label": next_label,
    }


def _board_context(db: Session, message: Optional[str] = None) -> dict:
    now = datetime.now(timezone.utc)
    with_lines = (
        selectinload(Order.items),
        selectinload(Order.drinks),
        selectinload(Order.user),
        selectinload(Order.status_log).selectinload(OrderStatusLog.changed_by),
    )
    paid = Order.payment_status == PaymentStatusEnum.PAID

    waiting = (
        db.query(Order).options(*with_lines)
        .filter(paid, Order.status != OrderStatEnum.CLOSED)
        .order_by(Order.created_at.asc())      # oldest first
        .all()
    )
    recent = (
        db.query(Order).options(*with_lines)
        .filter(paid, Order.status == OrderStatEnum.CLOSED)
        .order_by(Order.updated_at.desc())
        .limit(RECENT_LIMIT)
        .all()
    )

    columns = [
        {
            "title": title,
            "cards": [_card(o, now) for o in waiting if o.status == status],
        }
        for status, title in COLUMNS
    ]
    return {"columns": columns, "recent": [_card(o, now) for o in recent], "message": message}


@router.get("", response_class=HTMLResponse)
def kitchen_page(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    if user.role not in STAFF:
        return RedirectResponse(url="/welcome", status_code=303)

    context = _board_context(db)
    context["user"] = user
    context["shop"] = get_state(db)
    return templates.TemplateResponse(request, "kitchen.html", context)


@router.get("/board", response_class=HTMLResponse)
def kitchen_board(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """Just the board. The page asks for it every few seconds."""
    _need_staff(user)
    return templates.TemplateResponse(request, "_kitchen_board.html", _board_context(db))


@router.post("/orders/{order_id}/status", response_class=HTMLResponse)
def kitchen_change_status(
        request: Request,
        order_id: uuid.UUID,
        status: str = Form(...),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    worker = _need_staff(user)
    try:
        new_status = OrderStatEnum(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unknown status")

    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    message = None
    # Pressing the same button twice (or two workers at once) is harmless
    if order.status != new_status:
        try:
            change_status(db, order, new_status, worker)
        except HTTPException as error:
            message = str(error.detail)

    return templates.TemplateResponse(
        request, "_kitchen_board.html", _board_context(db, message)
    )


# ---------- Pause / reopen orders ----------

PAUSE_CHOICES = {0, 15, 30, 60}   # minutes; 0 = until someone reopens


@router.get("/shop", response_class=HTMLResponse)
def shop_control(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    _need_staff(user)
    return templates.TemplateResponse(request, "_shop_control.html", {"shop": get_state(db)})


@router.post("/shop", response_class=HTMLResponse)
def shop_change(
        request: Request,
        action: str = Form(...),
        minutes: str = Form("0"),
        message: str = Form(""),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    worker = _need_staff(user)
    if action not in ("open", "pause"):
        raise HTTPException(status_code=400, detail="Unknown action")
    try:
        pause_minutes = int(minutes)
    except ValueError:
        pause_minutes = -1
    if pause_minutes not in PAUSE_CHOICES:
        raise HTTPException(status_code=400, detail="Unknown pause length")

    state = set_state(db, worker, accepting=(action == "open"), pause_minutes=pause_minutes, message=message)
    return templates.TemplateResponse(request, "_shop_control.html", {"shop": state})