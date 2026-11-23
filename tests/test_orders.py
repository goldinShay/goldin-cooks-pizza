import copy
from decimal import Decimal

from app.enums.price_kind_enum import PriceKindEnum
from app.models.price import Price
from tests.helpers import ORDER, money, pay_order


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


def test_kitchen_queue_only_shows_paid_orders(api, alice, worker):
    order_id = _new_order(api, alice)

    def queue():
        return [order["id"] for order in api(worker).get("/orders").json()]

    assert order_id not in queue()
    pay_order(api, alice, order_id)
    assert order_id in queue()


def test_status_only_moves_forward_for_workers(api, alice, worker, admin):
    order_id = _new_order(api, alice)
    url = f"/orders/{order_id}/status"

    # The kitchen does not touch unpaid orders
    assert api(worker).patch(url, json={"status": "IN_PROGRESS"}).status_code == 400

    pay_order(api, alice, order_id)
    assert api(alice).patch(url, json={"status": "IN_PROGRESS"}).status_code == 403
    assert api(worker).patch(url, json={"status": "IN_PROGRESS"}).status_code == 200
    assert api(worker).patch(url, json={"status": "RECEIVED"}).status_code == 400
    assert api(admin).patch(url, json={"status": "RECEIVED"}).status_code == 200


# ---------- The live price preview ----------

def test_preview_matches_the_real_order_and_saves_nothing(api, alice):
    response = api(alice).post("/orders/preview", json=ORDER)
    assert response.status_code == 200
    preview = response.json()

    assert money(preview["total_amount"]) == Decimal("14.30")
    assert money(preview["vat_amount"]) == Decimal("1.18")
    assert preview["staff_discount_applied"] is False
    assert [line["quantity"] for line in preview["lines"]] == [1, 1]
    assert "Mushrooms" in preview["lines"][0]["description"]
    assert preview["lines"][1]["description"] == "Chocomel"

    assert api(alice).get("/orders/me").json() == []  # nothing was saved

    created = api(alice).post("/orders", json=ORDER).json()
    assert money(created["total_amount"]) == money(preview["total_amount"])


def test_preview_shows_the_staff_discount(api, worker):
    preview = api(worker).post("/orders/preview", json=ORDER).json()
    assert money(preview["total_amount"]) == Decimal("12.87")
    assert preview["staff_discount_applied"] is True


def test_preview_needs_a_login_and_a_basket(api, alice):
    assert api(None).post("/orders/preview", json=ORDER).status_code == 401
    assert api(alice).post("/orders/preview", json={}).status_code == 422


def test_inactive_items_cannot_be_ordered(api, alice, db):
    db.query(Price).filter(
        Price.kind == PriceKindEnum.TOPPING, Price.code == "MUSHROOMS"
    ).update({"is_active": False})
    db.commit()

    assert api(alice).post("/orders", json=ORDER).status_code == 400