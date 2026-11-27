from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.roles import require_worker
from app.schemas.shop import ShopStatusRead, ShopStatusUpdate
from app.services.shop import ShopState, get_state, set_state

router = APIRouter(prefix="/shop", tags=["shop"])


def _read(state: ShopState) -> ShopStatusRead:
    return ShopStatusRead(
        accepting_orders=state.accepting,
        message=None if state.accepting else state.public_message,
        reopens_at=state.reopens_at,
    )


@router.get("", response_model=ShopStatusRead)
def shop_status(db: Session = Depends(get_db)):
    """Is the shop taking orders? Public: pages and apps check this."""
    return _read(get_state(db))


@router.put("", response_model=ShopStatusRead)
def change_shop_status(
        payload: ShopStatusUpdate,
        db: Session = Depends(get_db),
        staff: User = Depends(require_worker),
):
    """Open or pause the shop. Workers and admins."""
    return _read(set_state(db, staff, payload.accepting_orders, payload.pause_minutes, payload.message))