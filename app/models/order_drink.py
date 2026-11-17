import uuid

from sqlalchemy import Column
from sqlalchemy import Enum
from sqlalchemy import ForeignKey
from sqlalchemy import Integer
from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.enums.drinks_enum import DrinksEnum


class OrderDrink(Base):
    __tablename__ = "order_drinks"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    drink = Column(
        Enum(DrinksEnum),
        nullable=False
    )

    quantity = Column(
        Integer,
        nullable=False,
        default=1
    )

    # Price per drink AS CHARGED (incl. VAT, after any discount)
    unit_price = Column(
        Numeric(10, 2),
        nullable=False
    )

    # VAT rate at the time of the order, 0.09 means 9%
    vat_rate = Column(
        Numeric(4, 2),
        nullable=False,
        server_default="0.09"
    )

    order = relationship("Order", back_populates="drinks")