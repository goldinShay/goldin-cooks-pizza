import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.price import Price
from app.models.user import User
from app.roles import require_admin
from app.schemas.price import PriceRead, PriceUpdate
from app.services.prices import prices_by_group, update_price

router = APIRouter(prefix="/prices", tags=["prices"])


@router.get("", response_model=List[PriceRead])
def list_prices(
        db: Session = Depends(get_db),
        admin: User = Depends(require_admin),
):
    """Every price row, active or not. (Customers use GET /menu instead.)"""
    return [row for group in prices_by_group(db) for row in group["rows"]]


@router.patch("/{price_id}", response_model=PriceRead)
def change_price(
        price_id: uuid.UUID,
        payload: PriceUpdate,
        db: Session = Depends(get_db),
        admin: User = Depends(require_admin),
):
    row = db.get(Price, price_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Price not found")
    return update_price(db, row, payload.price, payload.is_active, admin)