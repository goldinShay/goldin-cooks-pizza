"""Is the shop taking orders right now?"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.enums.role_enum import RoleEnum
from app.models.shop_status import ShopStatus
from app.models.user import User

SHOP_ROW_ID = 1
DEFAULT_MESSAGE = "We are not taking orders right now. Please try again a little later."
MAX_MESSAGE = 140


@dataclass
class ShopState:
    accepting: bool
    message: Optional[str] = None
    reopens_at: Optional[datetime] = None
    changed_by: Optional[str] = None
    changed_at: Optional[datetime] = None

    @property
    def public_message(self) -> str:
        return self.message or DEFAULT_MESSAGE


def _short_name(user: Optional[User]) -> Optional[str]:
    if user is None:
        return None
    return f"{user.first_name} {user.last_name[:1]}."


def get_state(db: Session, now: Optional[datetime] = None) -> ShopState:
    """The current state. A timed pause that has run out counts as open again,
    so nothing has to run in the background."""
    now = now or datetime.now(timezone.utc)
    row = db.get(ShopStatus, SHOP_ROW_ID)

    if row is None or row.accepting_orders:
        return ShopState(accepting=True)
    if row.reopen_at is not None and row.reopen_at <= now:
        return ShopState(accepting=True)

    return ShopState(
        accepting=False,
        message=row.message,
        reopens_at=row.reopen_at,
        changed_by=_short_name(row.changed_by),
        changed_at=row.changed_at,
    )


def ensure_accepting(db: Session) -> None:
    """Call this before taking an order or a payment. Answers 503 while paused."""
    state = get_state(db)
    if not state.accepting:
        raise HTTPException(status_code=503, detail=state.public_message)


def set_state(
        db: Session,
        actor: User,
        accepting: bool,
        pause_minutes: Optional[int] = None,
        message: Optional[str] = None,
) -> ShopState:
    """Open the shop, or pause it (for some minutes, or until someone reopens)."""
    if actor.role not in (RoleEnum.WORKER, RoleEnum.ADMIN):
        raise HTTPException(status_code=403, detail="Not allowed")

    row = db.get(ShopStatus, SHOP_ROW_ID) or ShopStatus(id=SHOP_ROW_ID)

    if accepting:
        row.accepting_orders = True
        row.reopen_at = None
        row.message = None
    else:
        row.accepting_orders = False
        row.reopen_at = (
            datetime.now(timezone.utc) + timedelta(minutes=pause_minutes)
            if pause_minutes else None
        )
        row.message = (message or "").strip()[:MAX_MESSAGE] or None

    row.changed_by_id = actor.id
    db.add(row)
    db.commit()
    db.expire_all()
    return get_state(db)