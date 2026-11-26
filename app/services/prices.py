from decimal import Decimal, InvalidOperation
from typing import Dict, List

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.enums.drinks_enum import DrinksEnum
from app.enums.pizza_type_enum import PizzaTypeEnum
from app.enums.price_kind_enum import PriceKindEnum
from app.enums.role_enum import RoleEnum
from app.enums.toppings_enum import ToppingsEnum
from app.models.price import Price
from app.models.price_change_log import PriceChangeLog
from app.models.user import User

MAX_PRICE = Decimal("250.00")
CENT = Decimal("0.01")

# The order in which things are shown: the order of your enums
_CODE_ORDER: Dict[PriceKindEnum, List[str]] = {
    PriceKindEnum.PIZZA: [p.value for p in PizzaTypeEnum],
    PriceKindEnum.TOPPING: [t.value for t in ToppingsEnum if t != ToppingsEnum.NONE],
    PriceKindEnum.DRINK: [d.value for d in DrinksEnum],
}
_KIND_TITLES = {
    PriceKindEnum.PIZZA: "Pizzas",
    PriceKindEnum.TOPPING: "Toppings (each topping is added to the pizza price)",
    PriceKindEnum.DRINK: "Drinks",
}


def prices_by_group(db: Session) -> List[dict]:
    """All price rows, grouped and in the order of your enums."""
    rows = db.query(Price).all()
    groups = []
    for kind, codes in _CODE_ORDER.items():
        wanted = [r for r in rows if r.kind == kind]
        wanted.sort(key=lambda r: codes.index(r.code) if r.code in codes else len(codes))
        groups.append({"title": _KIND_TITLES[kind], "rows": wanted})
    return groups


def parse_price(raw: str) -> Decimal:
    """'3,10' and '3.10' both work. Raises a friendly error for anything else."""
    try:
        value = Decimal((raw or "").strip().replace(",", "."))
    except InvalidOperation:
        raise HTTPException(status_code=400, detail="Please enter a valid price, for example 3.10")
    return value


def update_price(db: Session, row: Price, new_price: Decimal, is_active: bool, actor: User) -> Price:
    """Changes a price and/or its on/off switch, and logs it. Admins only."""
    if actor.role != RoleEnum.ADMIN:
        raise HTTPException(status_code=403, detail="Not allowed")

    if not new_price.is_finite() or new_price < 0 or new_price > MAX_PRICE:
        raise HTTPException(status_code=400, detail=f"A price must be between 0 and {MAX_PRICE:.0f}")
    if new_price != new_price.quantize(CENT):
        raise HTTPException(status_code=400, detail="Use at most two decimals, for example 3.10")
    new_price = new_price.quantize(CENT)

    if new_price == row.price and is_active == row.is_active:
        return row   # nothing to do, nothing to log

    db.add(
        PriceChangeLog(
            price_id=row.id,
            kind=row.kind.value,
            code=row.code,
            from_price=row.price,
            to_price=new_price,
            from_active=row.is_active,
            to_active=is_active,
            changed_by_id=actor.id,
        )
    )
    row.price = new_price
    row.is_active = is_active
    db.commit()
    db.refresh(row)
    return row