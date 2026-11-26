from tests.helpers import ORDER, pay_order


def _paid_order(api, user):
    order_id = api(user).post("/orders", json=ORDER).json()["id"]
    pay_order(api, user, order_id)
    return order_id


def _press(api, who, order_id, status):
    return api(who).post(f"/kitchen/orders/{order_id}/status", data={"status": status})


def _history(api, who, order_id):
    return api(who).get(f"/orders/{order_id}/history")


def test_every_status_change_is_recorded_with_who_did_it(api, alice, worker, admin):
    order_id = _paid_order(api, alice)

    _press(api, worker, order_id, "IN_PROGRESS")
    api(worker).patch(f"/orders/{order_id}/status", json={"status": "READY"})   # via the API
    _press(api, admin, order_id, "RECEIVED")                                    # an admin correction

    entries = _history(api, worker, order_id).json()
    assert [(e["from_status"], e["to_status"], e["changed_by"]) for e in entries] == [
        ("RECEIVED", "IN_PROGRESS", "Worker Tester"),
        ("IN_PROGRESS", "READY", "Worker Tester"),
        ("READY", "RECEIVED", "Admin Tester"),
    ]


def test_refused_or_repeated_presses_leave_no_trace(api, alice, worker):
    order_id = _paid_order(api, alice)

    _press(api, worker, order_id, "IN_PROGRESS")
    _press(api, worker, order_id, "IN_PROGRESS")   # same button twice
    _press(api, worker, order_id, "RECEIVED")      # a worker going backwards: refused

    assert len(_history(api, worker, order_id).json()) == 1


def test_history_is_for_staff_only(api, alice, worker):
    order_id = _paid_order(api, alice)
    assert _history(api, alice, order_id).status_code == 403
    assert _history(api, None, order_id).status_code == 401
    assert _history(api, worker, order_id).status_code == 200


def test_kitchen_board_shows_who_started_and_finished(api, alice, worker, admin):
    order_id = _paid_order(api, alice)

    _press(api, worker, order_id, "IN_PROGRESS")
    assert "Started by Worker T." in api(admin).get("/kitchen/board").text

    _press(api, admin, order_id, "READY")
    board = api(admin).get("/kitchen/board").text
    assert "Started by Worker T." in board
    assert "ready by Admin T." in board

    _press(api, admin, order_id, "CLOSED")
    assert "Made by Worker T." in api(admin).get("/kitchen/board").text


def test_only_staff_see_the_history_on_the_tracking_page(api, alice, worker):
    order_id = _paid_order(api, alice)
    _press(api, worker, order_id, "IN_PROGRESS")

    assert "Kitchen history" not in api(alice).get(f"/track/{order_id}").text

    staff_page = api(worker).get(f"/track/{order_id}").text
    assert "Kitchen history" in staff_page
    assert "Worker Tester" in staff_page