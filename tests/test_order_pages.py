from app.enums.toppings_enum import ToppingsEnum
from tests.helpers import ORDER, PIZZA, pay_order

# What the browser sends when you press "Place order": 1 pizza + mushrooms, 1 Chocomel
FORM = {
    "pizza_type": [PIZZA],
    "topping_1": [ToppingsEnum.MUSHROOMS.value],
    "topping_2": ["NONE"],
    "pizza_qty": ["1"],
    "drink_CHOCOMEL": "1",
}


def _new_order(api, user):
    return api(user).post("/orders", json=ORDER).json()["id"]


def _start_payment(api, user, order_id):
    response = api(user).post(f"/payments/orders/{order_id}")
    return response.json()["checkout_url"].rsplit("/", 1)[-1]


# ---------- The order page ----------

def test_order_page_needs_a_login(api):
    response = api(None).get("/order/new", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_order_page_shows_the_menu(api, alice):
    page = api(alice).get("/order/new").text
    assert "Mushrooms" in page
    assert "Chocomel" in page
    assert "Coca-Cola" in page
    assert "/static/js/htmx.min.js" in page


def test_add_pizza_row_fragment(api, alice):
    response = api(alice).get("/order/pizza-row")
    assert response.status_code == 200
    assert 'name="topping_1"' in response.text
    assert api(None).get("/order/pizza-row").status_code == 401


# ---------- The live basket ----------

def test_basket_preview_shows_the_price(api, alice, worker):
    customer = api(alice).post("/order/preview", data=FORM)
    assert customer.status_code == 200
    assert "€14.30" in customer.text
    assert "Staff discount" not in customer.text

    staff = api(worker).post("/order/preview", data=FORM)
    assert "€12.87" in staff.text
    assert "Staff discount" in staff.text


def test_basket_preview_handles_an_empty_or_broken_basket(api, alice):
    assert "basket is empty" in api(alice).post("/order/preview", data={}).text

    broken = dict(FORM, drink_CHOCOMEL="banana")
    assert "not valid" in api(alice).post("/order/preview", data=broken).text

    assert api(None).post("/order/preview", data=FORM).status_code == 401


# ---------- Placing the order ----------

def test_placing_an_order_starts_the_payment(api, alice):
    response = api(alice).post("/order", data=FORM, follow_redirects=False)
    assert response.status_code == 303
    assert "/payments/fake/checkout/" in response.headers["location"]

    orders = api(alice).get("/orders/me").json()
    assert len(orders) == 1
    assert orders[0]["payment_status"] == "pending"
    assert orders[0]["total_amount"] in ("14.30", 14.3)


def test_placing_an_empty_order_shows_the_page_again(api, alice):
    response = api(alice).post("/order", data={}, follow_redirects=False)
    assert response.status_code == 400
    assert "check your basket" in response.text
    assert api(alice).get("/orders/me").json() == []


# ---------- Following an order ----------

def test_who_may_open_the_tracking_page(api, alice, bob, worker):
    order_id = _new_order(api, alice)
    order_number = api(alice).get(f"/orders/{order_id}").json()["order_number"]

    page = api(alice).get(f"/track/{order_id}")
    assert page.status_code == 200
    assert order_number in page.text
    assert api(worker).get(f"/track/{order_id}").status_code == 200
    assert api(bob).get(f"/track/{order_id}").status_code == 404

    anonymous = api(None).get(f"/track/{order_id}", follow_redirects=False)
    assert anonymous.status_code == 303


def test_tracking_page_follows_the_payment_and_the_kitchen(api, alice, worker):
    order_id = _new_order(api, alice)

    unpaid = api(alice).get(f"/track/{order_id}/status").text
    assert "not paid yet" in unpaid
    assert "Pay now" in unpaid
    assert "hx-trigger" in unpaid          # keeps refreshing itself

    pay_order(api, alice, order_id)
    paid = api(alice).get(f"/track/{order_id}/status").text
    assert "Payment received" in paid
    assert "Being prepared" in paid
    assert "Pay now" not in paid

    api(worker).patch(f"/orders/{order_id}/status", json={"status": "IN_PROGRESS"})
    api(worker).patch(f"/orders/{order_id}/status", json={"status": "READY"})
    api(worker).patch(f"/orders/{order_id}/status", json={"status": "CLOSED"})
    done = api(alice).get(f"/track/{order_id}/status").text
    assert "hx-trigger" not in done        # finished: stops refreshing


def test_a_failed_payment_can_be_tried_again(api, alice, bob):
    order_id = _new_order(api, alice)
    reference = _start_payment(api, alice, order_id)
    api(alice).get(f"/payments/fake/decide/{reference}/failed", follow_redirects=False)

    page = api(alice).get(f"/track/{order_id}/status").text
    assert "Payment failed" in page
    assert "Try the payment again" in page

    retry = api(alice).post(f"/order/{order_id}/pay", follow_redirects=False)
    assert retry.status_code == 303
    assert "/payments/fake/checkout/" in retry.headers["location"]
    assert api(alice).get(f"/orders/{order_id}").json()["payment_status"] == "pending"

    assert api(bob).post(f"/order/{order_id}/pay", follow_redirects=False).status_code == 404


def test_fake_checkout_sends_the_customer_to_the_tracking_page(api, alice):
    order_id = _new_order(api, alice)
    reference = _start_payment(api, alice, order_id)
    response = api(alice).get(
        f"/payments/fake/decide/{reference}/paid", follow_redirects=False
    )
    assert response.headers["location"] == f"/track/{order_id}"