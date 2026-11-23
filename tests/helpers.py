from decimal import Decimal

from app.enums.drinks_enum import DrinksEnum
from app.enums.pizza_type_enum import PizzaTypeEnum
from app.enums.toppings_enum import ToppingsEnum


def money(value) -> Decimal:
    """JSON may give money as text or as a number: compare it as an exact Decimal."""
    return Decimal(str(value))


# First pizza type that is not CUSTOM. In the test database every pizza costs 10.00
PIZZA = next(p for p in PizzaTypeEnum if p.name != "CUSTOM").value

# 1 pizza with one topping (10.00 + 1.50) and 1 Chocomel (2.80)
ORDER = {
    "items": [
        {
            "pizza_type": PIZZA,
            "topping_1": ToppingsEnum.MUSHROOMS.value,
            "topping_2": ToppingsEnum.NONE.value,
            "quantity": 1,
        }
    ],
    "drinks": [{"drink": DrinksEnum.CHOCOMEL.value, "quantity": 1}],
}


def pay_order(api, user, order_id):
    """Pays an order through the fake provider, like a customer would."""
    response = api(user).post(f"/payments/orders/{order_id}")
    reference = response.json()["checkout_url"].rsplit("/", 1)[-1]
    api(user).get(f"/payments/fake/decide/{reference}/paid", follow_redirects=False)