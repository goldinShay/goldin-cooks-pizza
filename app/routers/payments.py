import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.enums.payment_status_enum import PaymentStatusEnum
from app.models.order import Order
from app.models.user import User
from app.services.payments import (
    FakeProvider,
    get_provider,
    update_order_from_provider,
)

router = APIRouter(prefix="/payments", tags=["payments"])


class StartPaymentResponse(BaseModel):
    checkout_url: str


class WebhookPayload(BaseModel):
    id: str


@router.post("/orders/{order_id}", response_model=StartPaymentResponse)
def start_payment(
        order_id: uuid.UUID,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    """The customer wants to pay: create a payment and return the checkout link."""
    order = db.get(Order, order_id)
    if order is None or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.payment_status == PaymentStatusEnum.PAID:
        raise HTTPException(status_code=400, detail="This order is already paid")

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

    return StartPaymentResponse(checkout_url=created.checkout_url)


@router.post("/webhook")
def webhook(payload: WebhookPayload, db: Session = Depends(get_db)):
    """The provider calls this when a payment changes.

    The request only says WHICH payment changed. The real status is asked
    from the provider, so a faked request can never mark an order as paid.
    Always answers 200, so the provider does not keep retrying.
    """
    update_order_from_provider(db, payload.id)
    return {"received": True}


# ---------- Fake checkout (development only) ----------

def _require_fake_provider() -> None:
    if settings.payment_provider != "fake":
        raise HTTPException(status_code=404, detail="Not found")


@router.get("/fake/checkout/{reference}", response_class=HTMLResponse)
def fake_checkout(reference: str):
    _require_fake_provider()
    payment = FakeProvider.get_payment(reference)
    if payment is None:
        raise HTTPException(
            status_code=404,
            detail="Unknown payment (the server may have restarted)",
        )
    base = f"/payments/fake/decide/{reference}"
    return f"""
    <html><body style="font-family: sans-serif; max-width: 420px; margin: 3rem auto;">
      <h2>Fake checkout</h2>
      <p>Order <b>{payment['order_number']}</b><br>
         Amount: <b>&euro; {payment['amount']}</b></p>
      <p><a href="{base}/paid">Pay (pretend)</a></p>
      <p><a href="{base}/failed">Payment fails</a></p>
      <p><a href="{base}/canceled">Cancel</a></p>
      <small>Development only. No real money moves.</small>
    </body></html>
    """


@router.get("/fake/decide/{reference}/{result}")
def fake_decide(reference: str, result: str, db: Session = Depends(get_db)):
    _require_fake_provider()
    outcomes = {
        "paid": PaymentStatusEnum.PAID,
        "failed": PaymentStatusEnum.FAILED,
        "canceled": PaymentStatusEnum.CANCELED,
    }
    if result not in outcomes:
        raise HTTPException(status_code=404, detail="Not found")

    FakeProvider.set_status(reference, outcomes[result])

    # The same code the real webhook runs
    order = update_order_from_provider(db, reference)
    if order is None:
        raise HTTPException(status_code=404, detail="Not found")
    return RedirectResponse(url=f"/orders/{order.id}")