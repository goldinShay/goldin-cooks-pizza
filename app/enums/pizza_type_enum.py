from enum import Enum


class PizzaTypeEnum(str, Enum):
    MARGHERITA = "MARGHERITA"
    HAWAIIAN = "HAWAIIAN"
    CUSTOM = "CUSTOM"