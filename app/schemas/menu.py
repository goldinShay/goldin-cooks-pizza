from decimal import Decimal
from typing import List

from pydantic import BaseModel


class MenuItem(BaseModel):
    code: str       # what the API expects when ordering, e.g. "COCA_COLA"
    name: str       # what to show a customer, e.g. "Coca-Cola"
    price: Decimal  # includes VAT. For a pizza this is the base price;
    # every chosen topping costs its own price on top.


class MenuRead(BaseModel):
    currency: str = "EUR"
    prices_include_vat: bool = True
    pizzas: List[MenuItem]
    toppings: List[MenuItem]
    drinks: List[MenuItem]