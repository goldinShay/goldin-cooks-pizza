from enum import Enum


class PriceKindEnum(str, Enum):
    PIZZA = "PIZZA"
    TOPPING = "TOPPING"
    DRINK = "DRINK"