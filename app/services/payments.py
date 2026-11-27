import secrets
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Optional, Protocol

from sqlalchemy.orm import Session

from app.config import settings
from app.enums.payment_status_enum import PaymentStatusEnum
from app.models.order import Order
from app.services.shop import ensure_accepting


@dataclass
class CreatedPayment:
    reference: str      # the provider's own id for this payment
    checkout_url: str   # where the customer goes to pay


class PaymentProvider(Protocol):
    """What every provider (fake, Mollie, Stripe) must be able to do."""

    name: str

    def create_payment(
            self, order_number: str, amount: Decimal, webhook_url: str
    ) -> CreatedPayment: ...

    def get_status(self, reference: str) -> PaymentStatusEnum: ...


class FakeProvider:
    """A pretend provider for development. No account and no real money.

    It remembers payments in memory only, so a server restart forgets them.
    """

    name = "fake"
    _payments: Dict[str, dict] = {}

    def create_payment(
            self, order_number: str, amount: Decimal, webhook_url: str
    ) -> CreatedPayment:
        reference = "fake_" + secrets.token_hex(8)
        self._payments[reference] = {
            "status": PaymentStatusEnum.PENDING,
            "order_number": order_number,
            "amount": amount,
        }
        checkout_url = f"{settings.public_base_url}/payments/fake/checkout/{reference}"
        return CreatedPayment(reference=reference, checkout_url=checkout_url)

    def get_status(self, reference: str) -> PaymentStatusEnum:
        payment = self._payments.get(reference)
        if payment is None:
            return PaymentStatusEnum.FAILED
        return payment["status"]

    # Only used by the fake checkout page, a real provider has its own page
    @classmethod
    def get_payment(cls, reference: str) -> Optional[dict]:
        return cls._payments.get(reference)

    @classmethod
    def set_status(cls, reference: str, status: PaymentStatusEnum) -> None:
        if reference in cls._payments:
            cls._payments[reference]["status"] = status


_provider = FakeProvider()


def get_provider() -> PaymentProvider:
    if settings.payment_provider == "fake":
        return _provider
    raise RuntimeError(f"Unknown payment provider: {settings.payment_provider}")


def update_order_from_provider(db: Session, reference: str) -> Optional[Order]:
    """The ONE place that changes an order's payment status.

    The real webhook will call exactly this. It never trusts the request:
    it asks the provider what the real status is.
    """
    order = db.query(Order).filter(Order.payment_reference == reference).first()
    if order is None:
        return None

    # A paid order never goes back (refunds will be handled separately)
    if order.payment_status == PaymentStatusEnum.PAID:
        return order

    order.payment_status = get_provider().get_status(reference)
    db.commit()
    db.refresh(order)
    return order


def start_payment(db: Session, order: Order) -> str:
    """Creates a payment for an order and returns the checkout link.

    Used by the JSON API and by the web pages.
    """
    ensure_accepting(db)   # no new payments while the shop is paused
    provider = get_provider()
    created = provider.create_payment(
        order_number=order.order_number,
        amount=order.total_amount,
        webhook_url=f"{settings.public_base_url}/payments/webhook",
    )

    order.payment_provider = provider.name
    order.payment_reference = created.reference
    order.payment_status = PaymentStatusEnum.PENDING
    db.commit()
    return created.checkout_url