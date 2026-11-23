from tests.helpers import ORDER


def _new_order(api, user):
    return api(user).post("/orders", json=ORDER).json()["id"]


def _start_payment(api, user, order_id):
    """Returns the provider's payment reference (the last part of the checkout link)."""
    response = api(user).post(f"/payments/orders/{order_id}")
    assert response.status_code == 200
    return response.json()["checkout_url"].rsplit("/", 1)[-1]


def _payment_status(api, user, order_id):
    return api(user).get(f"/orders/{order_id}").json()["payment_status"]


def test_full_payment_flow(api, alice):
    order_id = _new_order(api, alice)
    assert _payment_status(api, alice, order_id) == "unpaid"

    reference = _start_payment(api, alice, order_id)
    assert _payment_status(api, alice, order_id) == "pending"

    api(alice).get(f"/payments/fake/decide/{reference}/paid", follow_redirects=False)
    assert _payment_status(api, alice, order_id) == "paid"


def test_webhook_alone_cannot_mark_an_order_as_paid(api, alice):
    order_id = _new_order(api, alice)
    reference = _start_payment(api, alice, order_id)

    # Someone calls the webhook, but the provider never said "paid"
    assert api(None).post("/payments/webhook", json={"id": reference}).status_code == 200
    assert api(None).post("/payments/webhook", json={"id": "fake_nonsense"}).status_code == 200

    assert _payment_status(api, alice, order_id) == "pending"


def test_cannot_pay_twice(api, alice):
    order_id = _new_order(api, alice)
    reference = _start_payment(api, alice, order_id)
    api(alice).get(f"/payments/fake/decide/{reference}/paid", follow_redirects=False)

    assert api(alice).post(f"/payments/orders/{order_id}").status_code == 400


def test_cannot_pay_for_someone_elses_order(api, alice, bob):
    order_id = _new_order(api, alice)
    assert api(bob).post(f"/payments/orders/{order_id}").status_code == 404