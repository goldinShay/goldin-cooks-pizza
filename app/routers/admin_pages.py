"""Pages for admins only."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.enums.role_enum import RoleEnum
from app.models.price import Price
from app.models.price_change_log import PriceChangeLog
from app.models.role_change_log import RoleChangeLog
from app.models.user import User
from app.routers.pages import get_optional_user
from app.services.menu import display_name
from app.services.prices import parse_price, prices_by_group, update_price
from app.services.users import change_role, find_people
from app.templating import templates

router = APIRouter(prefix="/admin", include_in_schema=False)

RECENT_CHANGES = 10


def _need_admin(user: Optional[User]) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    if user.role != RoleEnum.ADMIN:
        raise HTTPException(status_code=403, detail="Not allowed")
    return user


def _people_context(db: Session, me: User, q: str = "", message=None, ok=True) -> dict:
    recent = (
        db.query(RoleChangeLog)
        .options(selectinload(RoleChangeLog.user), selectinload(RoleChangeLog.changed_by))
        .order_by(RoleChangeLog.changed_at.desc())
        .limit(RECENT_CHANGES)
        .all()
    )
    return {
        "user": me,          # the header of every page uses "user"
        "me": me,
        "q": q,
        "people": find_people(db, q),
        "roles": list(RoleEnum),
        "recent": recent,
        "message": message,
        "ok": ok,
    }


@router.get("/people", response_class=HTMLResponse)
def people_page(
        request: Request,
        q: str = "",
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    if user.role != RoleEnum.ADMIN:
        return RedirectResponse(url="/welcome", status_code=303)
    return templates.TemplateResponse(request, "admin_people.html", _people_context(db, user, q))


@router.get("/people/table", response_class=HTMLResponse)
def people_table(
        request: Request,
        q: str = "",
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    """Just the table. The search box asks for it while you type."""
    admin = _need_admin(user)
    return templates.TemplateResponse(request, "_people_table.html", _people_context(db, admin, q))


@router.post("/people/{user_id}/role", response_class=HTMLResponse)
def set_role(
        request: Request,
        user_id: uuid.UUID,
        role: str = Form(...),
        q: str = Form(""),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    admin = _need_admin(user)
    try:
        new_role = RoleEnum(role)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unknown role")

    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Person not found")

    message, ok = None, True
    try:
        before = target.role
        change_role(db, target, new_role, admin)
        if before != new_role:
            message = f"{target.first_name} {target.last_name} is now {new_role.value.title()}."
    except HTTPException as error:
        message, ok = str(error.detail), False

    context = _people_context(db, admin, q, message, ok)
    return templates.TemplateResponse(request, "_people_table.html", context)


# ---------- Prices ----------

def _prices_context(db: Session, me: User, message=None, ok=True) -> dict:
    groups = prices_by_group(db)
    for group in groups:
        group["rows"] = [{"row": row, "name": display_name(row.code)} for row in group["rows"]]

    recent = (
        db.query(PriceChangeLog)
        .options(selectinload(PriceChangeLog.changed_by))
        .order_by(PriceChangeLog.changed_at.desc())
        .limit(RECENT_CHANGES)
        .all()
    )
    return {
        "user": me, "me": me, "groups": groups, "recent": recent,
        "message": message, "ok": ok,
    }


@router.get("/prices", response_class=HTMLResponse)
def prices_page(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    if user.role != RoleEnum.ADMIN:
        return RedirectResponse(url="/welcome", status_code=303)
    return templates.TemplateResponse(request, "admin_prices.html", _prices_context(db, user))


@router.post("/prices/{price_id}", response_class=HTMLResponse)
def save_price(
        request: Request,
        price_id: uuid.UUID,
        price: str = Form(""),     # empty is allowed here, so we can explain it nicely
        active: str = Form("1"),
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    admin = _need_admin(user)
    row = db.get(Price, price_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Price not found")

    message, ok = None, True
    try:
        before = (row.price, row.is_active)
        update_price(db, row, parse_price(price), active == "1", admin)
        if before != (row.price, row.is_active):
            state = "on the menu" if row.is_active else "hidden"
            message = f"{display_name(row.code)}: €{row.price:.2f}, {state}."
    except HTTPException as error:
        message, ok = str(error.detail), False

    return templates.TemplateResponse(request, "_prices_list.html", _prices_context(db, admin, message, ok))