from sqlalchemy import Boolean
from sqlalchemy import Column
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import Integer
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class ShopStatus(Base):
    """Is the shop taking orders? A table with ONE row (id 1)."""

    __tablename__ = "shop_status"

    id = Column(
        Integer,
        primary_key=True,
        autoincrement=False
    )

    accepting_orders = Column(
        Boolean,
        nullable=False,
        default=True
    )

    # A timed pause ends by itself at this moment. Empty = until someone reopens.
    reopen_at = Column(
        DateTime(timezone=True),
        nullable=True
    )

    # Shown to customers while paused, e.g. "The oven is being repaired"
    message = Column(
        String(140),
        nullable=True
    )

    changed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )

    changed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    changed_by = relationship("User")