from decimal import Decimal

from app.enums.price_kind_enum import PriceKindEnum
from app.models.price import Price
from tests.helpers import money


def test_menu_is_public_and_shows_prices(api):
    response = api(None).get("/menu")
    assert response.status_code == 200
    menu = response.json()

    assert menu["currency"] == "EUR"
    assert menu["prices_include_vat"] is True

    drinks = {drink["code"]: drink for drink in menu["drinks"]}
    assert money(drinks["CHOCOMEL"]["price"]) == Decimal("2.80")
    assert drinks["COCA_COLA"]["name"] == "Coca-Cola"

    assert len(menu["pizzas"]) > 0
    assert "NONE" not in [topping["code"] for topping in menu["toppings"]]


def test_menu_hides_inactive_items(api, db):
    db.query(Price).filter(
        Price.kind == PriceKindEnum.TOPPING, Price.code == "MUSHROOMS"
    ).update({"is_active": False})
    db.commit()

    codes = [topping["code"] for topping in api(None).get("/menu").json()["toppings"]]
    assert "MUSHROOMS" not in codes
    assert len(codes) > 0