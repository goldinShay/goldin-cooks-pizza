"""The customer's own pages: order history and profile."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.enums.order_status_enum import OrderStatEnum
from app.enums.payment_status_enum import PaymentStatusEnum
from app.models.order import Order
from app.models.user import User
from app.routers.order_pages import STEPS, read_form
from app.routers.pages import get_optional_user
from app.schemas.user import UserUpdate
from app.services.menu import display_name
from app.services.orders import SHOP_TZ
from app.services.users import update_profile
from app.templating import templates

router = APIRouter(include_in_schema=False)

HISTORY_LIMIT = 50
STEP_LABELS = dict(STEPS)

PROFILE_FIELDS = [
    "first_name", "middle_name", "last_name", "username",
    "phone_number", "date_of_birth",
    "street", "house_number", "house_number_suffix", "postal_code", "city",
]


# ---------- My orders ----------

def _summary(order: Order) -> str:
    parts = []
    for item in order.items:
        names = [display_name(item.pizza_type.value)]
        for topping in (item.topping_1, item.topping_2):
            if topping.value != "NONE":
                names.append(display_name(topping.value))
        parts.append(f"{item.quantity} × {' + '.join(names)}")
    for drink in order.drinks:
        parts.append(f"{drink.quantity} × {display_name(drink.drink.value)}")
    return ", ".join(parts)


def _label_and_tone(order: Order):
    if order.payment_status == PaymentStatusEnum.PAID:
        tone = "ok" if order.status == OrderStatEnum.CLOSED else "progress"
        return STEP_LABELS[order.status], tone
    if order.payment_status == PaymentStatusEnum.PENDING:
        return "Waiting for payment", "info"
    if order.payment_status == PaymentStatusEnum.REFUNDED:
        return "Refunded", "info"
    return "Not paid yet", "warn"


@router.get("/my/orders", response_class=HTMLResponse)
def my_orders_page(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)

    orders = (
        db.query(Order)
        .options(selectinload(Order.items), selectinload(Order.drinks))
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(HISTORY_LIMIT)
        .all()
    )

    rows = []
    for order in orders:
        label, tone = _label_and_tone(order)
        rows.append({
            "order": order,
            "summary": _summary(order),
            "placed": order.created_at.astimezone(SHOP_TZ).strftime("%d %b %Y, %H:%M"),
            "label": label,
            "tone": tone,
        })
    return templates.TemplateResponse(request, "my_orders.html", {"user": user, "rows": rows})


# ---------- Edit profile ----------

def _values_from_user(user: User) -> dict:
    return {field: str(getattr(user, field) or "") for field in PROFILE_FIELDS}


def _render_profile(request, user, values, error=None, saved=False, status_code=200):
    context = {"user": user, "values": values, "error": error, "saved": saved}
    return templates.TemplateResponse(request, "profile.html", context, status_code=status_code)


@router.get("/profile", response_class=HTMLResponse)
def profile_page(
        request: Request,
        saved: Optional[str] = None,
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    return _render_profile(request, user, _values_from_user(user), saved=bool(saved))


@router.post("/profile")
def save_profile(
        request: Request,
        form=Depends(read_form),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")

    values = {field: (form.get(field) or "").strip() for field in PROFILE_FIELDS}
    try:
        payload = UserUpdate.model_validate({k: (v or None) for k, v in values.items()})
        update_profile(db, user, payload.model_dump())
    except ValueError:
        return _render_profile(
            request, user, values, status_code=400,
            error="Please check your details. The date of birth looks like 1990-04-23.",
        )
    except HTTPException as error:
        return _render_profile(request, user, values, error=str(error.detail), status_code=400)

    return RedirectResponse(url="/profile?saved=1", status_code=303)