from typing import Iterable, List

from sqlalchemy.orm import Session

from app.enums.drinks_enum import DrinksEnum
from app.enums.pizza_type_enum import PizzaTypeEnum
from app.enums.price_kind_enum import PriceKindEnum
from app.enums.toppings_enum import ToppingsEnum
from app.schemas.menu import MenuItem, MenuRead
from app.services.pricing import PriceMap, load_prices

# Codes that need a nicer name than the automatic one
NAME_OVERRIDES = {"COCA_COLA": "Coca-Cola"}


def display_name(code: str) -> str:
    """HAWAIIAN -> Hawaiian, KALAMATA_OLIVES -> Kalamata Olives."""
    return NAME_OVERRIDES.get(code, code.replace("_", " ").title())


def _items(prices: PriceMap, kind: PriceKindEnum, codes: Iterable[str]) -> List[MenuItem]:
    items = []
    for code in codes:
        row = prices.get((kind, code))  # inactive items are not in the map
        if row is not None:
            items.append(MenuItem(code=code, name=display_name(code), price=row.price))
    return items


def load_menu(db: Session) -> MenuRead:
    """Everything that can be ordered right now, in the order of your enums."""
    prices = load_prices(db)
    return MenuRead(
        pizzas=_items(prices, PriceKindEnum.PIZZA, [p.value for p in PizzaTypeEnum]),
        toppings=_items(
            prices,
            PriceKindEnum.TOPPING,
            [t.value for t in ToppingsEnum if t != ToppingsEnum.NONE],
        ),
        drinks=_items(prices, PriceKindEnum.DRINK, [d.value for d in DrinksEnum]),
    )