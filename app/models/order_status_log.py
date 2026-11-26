import uuid

from sqlalchemy import Column
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.order import Order


class OrderStatusLog(Base):
    """One row for every status change of an order: who, when, from what to what."""

    __tablename__ = "order_status_log"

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

    # Plain text on purpose (RECEIVED, IN_PROGRESS, ...): a history log is
    # written once and never changes, so it needs no database enum.
    from_status = Column(
        String(20),
        nullable=False
    )

    to_status = Column(
        String(20),
        nullable=False
    )

    # Who pressed the button. Stays empty if that user is deleted later.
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

    order = relationship("Order", back_populates="status_log")
    changed_by = relationship("User")


# The other side of the relationship, attached here so that
# app/models/order.py does not need to change.
Order.status_log = relationship(
    OrderStatusLog,
    back_populates="order",
    order_by=OrderStatusLog.changed_at,
    cascade="all, delete-orphan",
    passive_deletes=True,
)