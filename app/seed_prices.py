"""Fill the prices table.

Run from the project root:   python -m app.seed_prices

Safe to run many times: it only ADDS missing rows and never overwrites
a price that is already in the database.
"""
from decimal import Decimal

from app.database import SessionLocal
from app.enums.drinks_enum import DrinksEnum
from app.enums.pizza_type_enum import PizzaTypeEnum
from app.enums.price_kind_enum import PriceKindEnum
from app.enums.toppings_enum import ToppingsEnum
from app.models.price import Price

VAT_LOW = Decimal("0.09")  # food and non-alcoholic drinks

# Placeholders: change the real prices later with an UPDATE (see chat)
PLACEHOLDER_PIZZA_PRICE = Decimal("10.00")
PLACEHOLDER_TOPPING_PRICE = Decimal("1.50")

DRINK_PRICES = {
    DrinksEnum.WATER: Decimal("1.50"),
    DrinksEnum.SPARKLING_WATER: Decimal("1.50"),
    DrinksEnum.COCA_COLA: Decimal("1.80"),
    DrinksEnum.SPRITE: Decimal("1.80"),
    DrinksEnum.FANTA: Decimal("1.80"),
    DrinksEnum.CHOCOMEL: Decimal("2.80"),
}


def wanted_rows():
    for pizza in PizzaTypeEnum:
        yield PriceKindEnum.PIZZA, pizza.value, PLACEHOLDER_PIZZA_PRICE
    for topping in ToppingsEnum:
        if topping != ToppingsEnum.NONE:
            yield PriceKindEnum.TOPPING, topping.value, PLACEHOLDER_TOPPING_PRICE
    for drink in DrinksEnum:
        yield PriceKindEnum.DRINK, drink.value, DRINK_PRICES[drink]


def seed() -> None:
    db = SessionLocal()
    try:
        added = 0
        for kind, code, price in wanted_rows():
            exists = (
                db.query(Price)
                .filter(Price.kind == kind, Price.code == code)
                .first()
            )
            if exists:
                continue
            db.add(Price(kind=kind, code=code, price=price, vat_rate=VAT_LOW))
            added += 1
        db.commit()
        print(f"Added {added} price rows.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()