"""The web pages for ordering, paying and following an order."""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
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
from app.schemas.order import OrderCreate
from app.services.menu import load_menu
from app.services.orders import SHOP_TZ, create_order, full_name, price_order
from app.services.payments import start_payment
from app.services.shop import get_state
from app.templating import templates

router = APIRouter(include_in_schema=False)

# The steps a customer sees, in order
STEPS = [
    (OrderStatEnum.RECEIVED, "Order received"),
    (OrderStatEnum.IN_PROGRESS, "Being prepared"),
    (OrderStatEnum.READY, "Ready for pickup"),
    (OrderStatEnum.CLOSED, "Picked up"),
]
STEP_ORDER = [status for status, _ in STEPS]

CAN_PAY = (
    PaymentStatusEnum.UNPAID,
    PaymentStatusEnum.FAILED,
    PaymentStatusEnum.CANCELED,
)


async def read_form(request: Request):
    """Reads the submitted form. (Async, so the routes themselves can stay simple.)"""
    return await request.form()


def _need_login(user: Optional[User]) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


# ---------- Turning the form into an order ----------

def _basket_from_form(form, drink_codes: List[str]) -> Optional[OrderCreate]:
    """Returns None for an empty basket. Raises ValueError for nonsense."""
    items = [
        {"pizza_type": pizza, "topping_1": top1, "topping_2": top2, "quantity": qty or 1}
        for pizza, top1, top2, qty in zip(
            form.getlist("pizza_type"),
            form.getlist("topping_1"),
            form.getlist("topping_2"),
            form.getlist("pizza_qty"),
        )
    ]

    drinks = []
    for code in drink_codes:
        quantity = int((form.get(f"drink_{code}") or "0").strip())
        if quantity > 0:
            drinks.append({"drink": code, "quantity": quantity})

    if not items and not drinks:
        return None

    notes = (form.get("notes") or "").strip() or None
    return OrderCreate.model_validate({"items": items, "drinks": drinks, "notes": notes})


def _render_order_page(request, db, user, error=None, status_code=200):
    context = {"user": user, "menu": load_menu(db), "error": error, "shop": get_state(db)}
    return templates.TemplateResponse(
        request, "order_new.html", context, status_code=status_code
    )


# ---------- The order page ----------

@router.get("/order/new", response_class=HTMLResponse)
def order_new(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    return _render_order_page(request, db, user)


@router.get("/order/pizza-row", response_class=HTMLResponse)
def pizza_row(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """One more empty pizza row, added by the "Add another pizza" button."""
    _need_login(user)
    return templates.TemplateResponse(request, "_pizza_row.html", {"menu": load_menu(db)})


@router.post("/order/preview", response_class=HTMLResponse)
def order_preview(
        request: Request,
        form=Depends(read_form),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """The live basket: re-priced by the server every time something changes."""
    _need_login(user)
    drink_codes = [drink.code for drink in load_menu(db).drinks]
    context = {"priced": None, "message": None, "shop": get_state(db)}

    try:
        basket = _basket_from_form(form, drink_codes)
        if basket is None:
            context["message"] = "Your basket is empty. Add a pizza or a drink."
        else:
            context["priced"] = price_order(db, user.role, basket)
    except ValueError:
        context["message"] = "Something in your basket is not valid. Please check the amounts."
    except HTTPException as error:
        context["message"] = str(error.detail)

    return templates.TemplateResponse(request, "_basket.html", context)


@router.post("/order")
def place_order(
        request: Request,
        form=Depends(read_form),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """Creates the order, starts the payment and sends the customer to pay."""
    _need_login(user)
    drink_codes = [drink.code for drink in load_menu(db).drinks]

    try:
        basket = _basket_from_form(form, drink_codes)
        if basket is None:
            raise ValueError("empty")
        order = create_order(db, user, basket)
    except ValueError:
        return _render_order_page(
            request, db, user,
            error="Please check your basket and try again.", status_code=400,
        )
    except HTTPException as error:
        return _render_order_page(
            request, db, user, error=str(error.detail), status_code=400
        )

    return RedirectResponse(url=start_payment(db, order), status_code=303)


# ---------- Following an order ----------

def _load_order_for_viewer(db: Session, order_id: uuid.UUID, viewer: User) -> Order:
    order = (
        db.query(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.drinks),
            selectinload(Order.status_log).selectinload(OrderStatusLog.changed_by),
        )
        .filter(Order.id == order_id)
        .first()
    )
    is_staff = viewer.role in (RoleEnum.WORKER, RoleEnum.ADMIN)
    if order is None or (order.user_id != viewer.id and not is_staff):
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def _track_context(order: Order, viewer: User, db: Session) -> dict:
    paid = order.payment_status == PaymentStatusEnum.PAID
    picked_up = order.status == OrderStatEnum.CLOSED
    current = STEP_ORDER.index(order.status)

    steps = []
    for index, (_, label) in enumerate(STEPS):
        if picked_up or index < current:
            state = "done"
        elif index == current:
            state = "current"
        else:
            state = "todo"
        steps.append({"label": label, "state": state})

    is_staff = viewer.role in (RoleEnum.WORKER, RoleEnum.ADMIN)
    history = []
    if is_staff:   # customers never see who worked on their order
        history = [
            {
                "at": entry.changed_at.astimezone(SHOP_TZ).strftime("%H:%M"),
                "from": entry.from_status,
                "to": entry.to_status,
                "by": full_name(entry.changed_by) or "someone",
            }
            for entry in order.status_log
        ]

    return {
        "user": viewer,
        "order": order,
        "is_staff": is_staff,
        "history": history,
        "steps": steps,
        "paid": paid,
        "payment": order.payment_status.value,
        "finished": paid and picked_up,   # nothing more will change: stop refreshing
        "can_pay": order.user_id == viewer.id and order.payment_status in CAN_PAY,
        "shop": get_state(db),
    }


@router.get("/track/{order_id}", response_class=HTMLResponse)
def track(
        request: Request,
        order_id: uuid.UUID,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    order = _load_order_for_viewer(db, order_id, user)
    context = _track_context(order, user, db)
    context["placed_at"] = order.created_at.astimezone(SHOP_TZ)
    return templates.TemplateResponse(request, "track.html", context)


@router.get("/track/{order_id}/status", response_class=HTMLResponse)
def track_status(
        request: Request,
        order_id: uuid.UUID,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """Just the status block. The tracking page asks for it every few seconds."""
    _need_login(user)
    order = _load_order_for_viewer(db, order_id, user)
    return templates.TemplateResponse(
        request, "_track_status.html", _track_context(order, user, db)
    )


@router.post("/order/{order_id}/pay")
def pay_again(
        order_id: uuid.UUID,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """Start (or restart) the payment of your own order."""
    _need_login(user)
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.payment_status not in CAN_PAY:
        return RedirectResponse(url=f"/track/{order.id}", status_code=303)
    try:
        checkout_url = start_payment(db, order)
    except HTTPException:
        # The shop is paused: the tracking page explains it
        return RedirectResponse(url=f"/track/{order.id}", status_code=303)
    return RedirectResponse(url=checkout_url, status_code=303)