from datetime import datetime, timedelta, timezone

from app.models.shop_status import ShopStatus
from tests.helpers import ORDER, pay_order

FORM = {
    "pizza_type": [],      # filled in below
    "topping_1": ["NONE"],
    "topping_2": ["NONE"],
    "pizza_qty": ["1"],
}


def _pause(api, who, **body):
    return api(who).put("/shop", json={"accepting_orders": False, **body})


def _open(api, who):
    return api(who).put("/shop", json={"accepting_orders": True})


def _order_form():
    from tests.helpers import PIZZA
    return dict(FORM, pizza_type=[PIZZA])


# ---------- The default and who may change it ----------

def test_the_shop_is_open_by_default(api):
    status = api(None).get("/shop")
    assert status.status_code == 200
    assert status.json() == {"accepting_orders": True, "message": None, "reopens_at": None}


def test_only_staff_can_pause_the_shop(api, alice, worker, admin):
    assert _pause(api, alice).status_code == 403
    assert _pause(api, None).status_code == 401
    assert api(None).get("/shop").json()["accepting_orders"] is True

    assert _pause(api, worker).status_code == 200
    assert _open(api, admin).status_code == 200


# ---------- While paused ----------

def test_a_paused_shop_refuses_new_orders_and_says_why(api, alice, worker):
    _pause(api, worker, message="The oven is being repaired")

    status = api(None).get("/shop").json()
    assert status["accepting_orders"] is False
    assert status["message"] == "The oven is being repaired"

    refused = api(alice).post("/orders", json=ORDER)
    assert refused.status_code == 503
    assert "oven is being repaired" in refused.json()["detail"]
    assert api(alice).get("/orders/me").json() == []         # nothing was created


def test_the_pages_explain_the_pause(api, alice, worker):
    _pause(api, worker, message="We are very busy")

    for url in ("/", "/welcome", "/order/new"):
        who = None if url == "/" else alice
        page = api(who).get(url).text
        assert "not taking orders right now" in page, url
        assert "We are very busy" in page, url

    # the basket has no order button, and a hand-made order is refused anyway
    basket = api(alice).post("/order/preview", data=_order_form()).text
    assert "Place order and pay" not in basket
    assert "paused" in basket

    response = api(alice).post("/order", data=_order_form(), follow_redirects=False)
    assert response.status_code == 400
    assert "We are very busy" in response.text
    assert api(alice).get("/orders/me").json() == []


def test_a_paused_shop_takes_no_new_payments(api, alice, worker):
    order_id = api(alice).post("/orders", json=ORDER).json()["id"]    # placed while open
    _pause(api, worker)

    assert api(alice).post(f"/payments/orders/{order_id}").status_code == 503

    redirect = api(alice).post(f"/order/{order_id}/pay", follow_redirects=False)
    assert redirect.status_code == 303
    assert redirect.headers["location"] == f"/track/{order_id}"

    page = api(alice).get(f"/track/{order_id}/status").text
    assert "cannot pay yet" in page
    assert "Pay now" not in page


def test_orders_that_are_already_paid_carry_on(api, alice, worker):
    order_id = api(alice).post("/orders", json=ORDER).json()["id"]
    pay_order(api, alice, order_id)
    _pause(api, worker)

    response = api(worker).post(
        f"/kitchen/orders/{order_id}/status", data={"status": "IN_PROGRESS"}
    )
    assert response.status_code == 200
    assert api(alice).get(f"/orders/{order_id}").json()["status"] == "IN_PROGRESS"


# ---------- Reopening ----------

def test_reopening_lets_orders_in_again(api, alice, worker):
    _pause(api, worker, message="Back soon")
    assert api(alice).post("/orders", json=ORDER).status_code == 503

    reopened = _open(api, worker).json()
    assert reopened == {"accepting_orders": True, "message": None, "reopens_at": None}
    assert api(alice).post("/orders", json=ORDER).status_code == 201
    assert "not taking orders" not in api(alice).get("/welcome").text


def test_a_timed_pause_ends_by_itself(api, db, alice, worker):
    paused = _pause(api, worker, pause_minutes=30).json()
    assert paused["accepting_orders"] is False
    assert paused["reopens_at"] is not None
    assert api(alice).post("/orders", json=ORDER).status_code == 503

    # Pretend the 30 minutes are over
    db.query(ShopStatus).update({"reopen_at": datetime.now(timezone.utc) - timedelta(minutes=1)})
    db.commit()

    assert api(None).get("/shop").json()["accepting_orders"] is True
    assert api(alice).post("/orders", json=ORDER).status_code == 201


# ---------- The control on the kitchen page ----------

def test_the_kitchen_page_has_a_pause_control(api, alice, worker):
    page = api(worker).get("/kitchen").text
    assert "Taking orders" in page
    assert "Pause orders" in page

    paused = api(worker).post(
        "/kitchen/shop", data={"action": "pause", "minutes": "30", "message": "Oven problem"}
    )
    assert paused.status_code == 200
    assert "Orders are paused" in paused.text
    assert "Oven problem" in paused.text
    assert "by Worker T." in paused.text
    assert "Reopen orders now" in paused.text
    assert api(None).get("/shop").json()["accepting_orders"] is False

    reopened = api(worker).post("/kitchen/shop", data={"action": "open"})
    assert "Taking orders" in reopened.text
    assert api(None).get("/shop").json()["accepting_orders"] is True


def test_customers_cannot_use_the_kitchen_control(api, alice):
    assert api(alice).post("/kitchen/shop", data={"action": "pause"}).status_code == 403
    assert api(alice).get("/kitchen/shop").status_code == 403
    assert api(None).get("/shop").json()["accepting_orders"] is True


def test_the_pause_form_refuses_nonsense(api, worker):
    assert api(worker).post("/kitchen/shop", data={"action": "explode"}).status_code == 400
    assert api(worker).post("/kitchen/shop", data={"action": "pause", "minutes": "9999"}).status_code == 400