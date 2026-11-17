import uuid
from decimal import Decimal

from sqlalchemy import Boolean
from sqlalchemy import Column
from sqlalchemy import DateTime
from sqlalchemy import Enum
from sqlalchemy import Numeric
from sqlalchemy import String
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database import Base
from app.enums.price_kind_enum import PriceKindEnum


class Price(Base):
    """One row per sellable thing: a pizza type, a topping or a drink."""

    __tablename__ = "prices"
    __table_args__ = (
        UniqueConstraint("kind", "code", name="uq_prices_kind_code"),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    kind = Column(
        Enum(PriceKindEnum),
        nullable=False
    )

    # The enum value, e.g. "HAWAIIAN", "MUSHROOMS", "COCA_COLA"
    code = Column(
        String(50),
        nullable=False
    )

    # Price the customer pays, INCLUDING VAT
    price = Column(
        Numeric(10, 2),
        nullable=False
    )

    # 0.09 means 9%
    vat_rate = Column(
        Numeric(4, 2),
        nullable=False,
        default=Decimal("0.09")
    )

    # Hide an item without deleting it, so old orders stay valid
    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )