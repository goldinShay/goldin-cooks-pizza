import uuid

from sqlalchemy import Boolean
from sqlalchemy import Column
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import Numeric
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class PriceChangeLog(Base):
    """Every price or on/off change: what, from what to what, by whom, when."""

    __tablename__ = "price_change_log"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    price_id = Column(
        UUID(as_uuid=True),
        ForeignKey("prices.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    # Copied as text, so the log stays readable whatever happens to the price row
    kind = Column(
        String(20),
        nullable=False
    )

    code = Column(
        String(50),
        nullable=False
    )

    from_price = Column(
        Numeric(10, 2),
        nullable=False
    )

    to_price = Column(
        Numeric(10, 2),
        nullable=False
    )

    from_active = Column(
        Boolean,
        nullable=False
    )

    to_active = Column(
        Boolean,
        nullable=False
    )

    changed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )

    changed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    changed_by = relationship("User")