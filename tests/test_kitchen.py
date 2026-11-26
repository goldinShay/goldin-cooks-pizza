from tests.helpers import ORDER, pay_order


def _paid_order(api, user, notes=None):
    body = dict(ORDER)
    if notes:
        body["notes"] = notes
    order_id = api(user).post("/orders", json=body).json()["id"]
    pay_order(api, user, order_id)
    return order_id


def _press(api, worker, order_id, status):
    """What the button on the kitchen board sends."""
    return api(worker).post(
        f"/kitchen/orders/{order_id}/status", data={"status": status}
    )


def _status(api, user, order_id):
    return api(user).get(f"/orders/{order_id}").json()["status"]


# ---------- Who may open it ----------

def test_only_staff_may_open_the_kitchen(api, alice, worker, admin):
    anonymous = api(None).get("/kitchen", follow_redirects=False)
    assert anonymous.status_code == 303 and anonymous.headers["location"] == "/"

    customer = api(alice).get("/kitchen", follow_redirects=False)
    assert customer.status_code == 303 and customer.headers["location"] == "/welcome"

    assert api(worker).get("/kitchen").status_code == 200
    assert api(admin).get("/kitchen").status_code == 200

    assert api(alice).get("/kitchen/board").status_code == 403
    assert api(None).get("/kitchen/board").status_code == 401


# ---------- What the board shows ----------

def test_board_shows_paid_orders_with_the_details_the_cook_needs(api, alice, worker):
    unpaid_id = api(alice).post("/orders", json=ORDER).json()["id"]
    unpaid_number = api(alice).get(f"/orders/{unpaid_id}").json()["order_number"]

    paid_id = _paid_order(api, alice, notes="no onions please")
    paid_number = api(alice).get(f"/orders/{paid_id}").json()["order_number"]

    board = api(worker).get("/kitchen/board").text
    assert paid_number in board
    assert unpaid_number not in board
    assert "no onions please" in board
    assert "Mushrooms" in board and "Chocomel" in board
    assert "Alice T." in board
    assert "Start preparing" in board


# ---------- Moving an order along ----------

def test_worker_moves_an_order_through_the_kitchen(api, alice, worker):
    order_id = _paid_order(api, alice)

    assert _press(api, worker, order_id, "IN_PROGRESS").status_code == 200
    assert _status(api, alice, order_id) == "IN_PROGRESS"

    board = api(worker).get("/kitchen/board").text
    assert "Mark as ready" in board

    _press(api, worker, order_id, "READY")
    assert "Picked up" in api(worker).get("/kitchen/board").text

    _press(api, worker, order_id, "CLOSED")
    assert _status(api, alice, order_id) == "CLOSED"

    board = api(worker).get("/kitchen/board").text
    assert "Recently picked up" in board
    assert "Picked up</button>" not in board     # no more buttons for this order


def test_pressing_a_button_twice_is_harmless(api, alice, worker):
    order_id = _paid_order(api, alice)
    _press(api, worker, order_id, "IN_PROGRESS")
    again = _press(api, worker, order_id, "IN_PROGRESS")
    assert again.status_code == 200
    assert "forward" not in again.text           # no error message
    assert _status(api, alice, order_id) == "IN_PROGRESS"


def test_workers_cannot_move_an_order_backwards_but_admins_can(api, alice, worker, admin):
    order_id = _paid_order(api, alice)
    _press(api, worker, order_id, "IN_PROGRESS")

    refused = _press(api, worker, order_id, "RECEIVED")
    assert "Status can only move forward" in refused.text
    assert _status(api, alice, order_id) == "IN_PROGRESS"

    _press(api, admin, order_id, "RECEIVED")
    assert _status(api, alice, order_id) == "RECEIVED"


def test_customers_cannot_press_kitchen_buttons(api, alice):
    order_id = _paid_order(api, alice)
    assert _press(api, alice, order_id, "IN_PROGRESS").status_code == 403
    assert _status(api, alice, order_id) == "RECEIVED"


def test_unknown_status_is_refused(api, alice, worker):
    order_id = _paid_order(api, alice)
    assert _press(api, worker, order_id, "BANANA").status_code == 400