import copy
from decimal import Decimal

from tests.helpers import ORDER, money


def _new_order(api, user):
    return api(user).post("/orders", json=ORDER).json()["id"]


def test_normal_customer_pays_full_price(api, alice):
    response = api(alice).post("/orders", json=ORDER)
    assert response.status_code == 201
    data = response.json()
    assert money(data["total_amount"]) == Decimal("14.30")  # 11.50 + 2.80
    assert money(data["vat_amount"]) == Decimal("1.18")
    assert data["status"] == "RECEIVED"


def test_staff_get_ten_percent_off(api, worker):
    data = api(worker).post("/orders", json=ORDER).json()
    assert money(data["total_amount"]) == Decimal("12.87")  # 10.35 + 2.52
    assert money(data["vat_amount"]) == Decimal("1.06")


def test_client_cannot_choose_the_price(api, alice):
    cheeky = copy.deepcopy(ORDER)
    cheeky["items"][0]["unit_price"] = 0.01
    cheeky["total_amount"] = 0.01
    data = api(alice).post("/orders", json=cheeky).json()
    assert money(data["total_amount"]) == Decimal("14.30")


def test_empty_order_is_rejected(api, alice):
    assert api(alice).post("/orders", json={}).status_code == 422


def test_nobody_logged_in_cannot_order(api):
    assert api(None).post("/orders", json=ORDER).status_code == 401


def test_customer_cannot_see_someone_elses_order(api, alice, bob, worker):
    order_id = _new_order(api, alice)
    assert api(alice).get(f"/orders/{order_id}").status_code == 200
    assert api(bob).get(f"/orders/{order_id}").status_code == 404
    assert api(worker).get(f"/orders/{order_id}").status_code == 200


def test_only_staff_can_list_all_orders(api, alice, worker):
    assert api(alice).get("/orders").status_code == 403
    assert api(worker).get("/orders").status_code == 200


def test_status_only_moves_forward_for_workers(api, alice, worker, admin):
    order_id = _new_order(api, alice)
    url = f"/orders/{order_id}/status"

    assert api(alice).patch(url, json={"status": "IN_PROGRESS"}).status_code == 403
    assert api(worker).patch(url, json={"status": "IN_PROGRESS"}).status_code == 200
    assert api(worker).patch(url, json={"status": "RECEIVED"}).status_code == 400
    assert api(admin).patch(url, json={"status": "RECEIVED"}).status_code == 200