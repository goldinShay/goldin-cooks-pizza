from dataclasses import dataclass
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.enums.role_enum import RoleEnum
from app.models.user import User
from app.services.shop import get_state
from app.templating import templates

# These are the web pages. They stay out of /docs, which lists the JSON API.
router = APIRouter(include_in_schema=False)

STAFF = (RoleEnum.WORKER, RoleEnum.ADMIN)
ADMIN_ONLY = (RoleEnum.ADMIN,)


def get_optional_user(
        request: Request, db: Session = Depends(get_db)
) -> Optional[User]:
    """The logged-in user, or None.

    Pages use this to send visitors to the home page instead of
    showing a raw 401 error.
    """
    try:
        return get_current_user(request, db)
    except HTTPException:
        return None


@dataclass
class Tile:
    title: str
    text: str
    url: str
    icon: str
    ready: bool                          # False = shown as "Coming soon"
    roles: Optional[Tuple[RoleEnum, ...]] = None  # None = every logged-in user


# One list drives the welcome page. When a page is built, set ready=True.
TILES = [
    Tile("Order pizza", "Pick your pizza and drinks, then pay online.",
         "/order/new", "🍕", True),
    Tile("My orders", "Follow your orders and see your history.",
         "/my/orders", "🧾", True),
    Tile("Edit profile", "Your name, phone number and address.",
         "/profile", "👤", True),
    Tile("Order queue", "Paid orders waiting for the kitchen.",
         "/kitchen", "🍳", True, STAFF),
    Tile("People and roles", "See everyone and give someone a worker role.",
         "/admin/people", "🔑", True, ADMIN_ONLY),
    Tile("Prices", "Change pizza, topping and drink prices.",
         "/admin/prices", "💶", True, ADMIN_ONLY),
]


@router.get("/", response_class=HTMLResponse)
def home(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is not None:
        return RedirectResponse(url="/welcome", status_code=303)
    return templates.TemplateResponse(request, "home.html", {"user": None, "shop": get_state(db)})


@router.get("/welcome", response_class=HTMLResponse)
def welcome(
        request: Request,
        db: Session = Depends(get_db),
        user: Optional[User] = Depends(get_optional_user),
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)

    tiles = [t for t in TILES if t.roles is None or user.role in t.roles]
    context = {"user": user, "tiles": tiles, "is_staff": user.role in STAFF, "shop": get_state(db)}
    return templates.TemplateResponse(request, "welcome.html", context)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/", status_code=303)