from decimal import Decimal

from app.enums.price_kind_enum import PriceKindEnum
from app.models.price import Price
from tests.helpers import ORDER, money


def _row(db, kind, code):
    return db.query(Price).filter(Price.kind == kind, Price.code == code).one()


def _save(api, who, row, price, active="1"):
    """What the Save button next to a price sends."""
    return api(who).post(f"/admin/prices/{row.id}", data={"price": price, "active": active})


def _menu_price(api, group, code):
    items = api(None).get("/menu").json()[group]
    return next((money(item["price"]) for item in items if item["code"] == code), None)


# ---------- Who may use it ----------

def test_only_admins_may_open_the_prices_page(api, alice, worker, admin):
    anonymous = api(None).get("/admin/prices", follow_redirects=False)
    assert anonymous.status_code == 303 and anonymous.headers["location"] == "/"

    for not_an_admin in (alice, worker):
        response = api(not_an_admin).get("/admin/prices", follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/welcome"

    page = api(admin).get("/admin/prices").text
    assert "Chocomel" in page and "2.80" in page


def test_only_admins_can_change_prices(api, db, alice, worker):
    row = _row(db, PriceKindEnum.DRINK, "CHOCOMEL")
    assert _save(api, alice, row, "0.01").status_code == 403
    assert _save(api, worker, row, "0.01").status_code == 403
    assert _save(api, None, row, "0.01").status_code == 401
    assert _menu_price(api, "drinks", "CHOCOMEL") == Decimal("2.80")


# ---------- Changing a price ----------

def test_a_new_price_applies_to_new_orders_but_not_to_old_ones(api, db, alice, admin):
    old_order = api(alice).post("/orders", json=ORDER).json()          # 11.50 + 2.80 = 14.30

    row = _row(db, PriceKindEnum.DRINK, "CHOCOMEL")
    response = _save(api, admin, row, "3,10")                          # a Dutch comma works, too
    assert response.status_code == 200
    assert "Chocomel: €3.10, on the menu." in response.text

    assert _menu_price(api, "drinks", "CHOCOMEL") == Decimal("3.10")
    new_order = api(alice).post("/orders", json=ORDER).json()
    assert money(new_order["total_amount"]) == Decimal("14.60")        # 11.50 + 3.10

    untouched = api(alice).get(f"/orders/{old_order['id']}").json()
    assert money(untouched["total_amount"]) == Decimal("14.30")        # history keeps its price


def test_a_hidden_item_leaves_the_menu_and_cannot_be_ordered(api, db, alice, admin):
    row = _row(db, PriceKindEnum.TOPPING, "MUSHROOMS")

    assert "hidden" in _save(api, admin, row, "1.50", active="0").text
    assert _menu_price(api, "toppings", "MUSHROOMS") is None
    assert api(alice).post("/orders", json=ORDER).status_code == 400
    assert "price-hidden" in api(admin).get("/admin/prices").text

    _save(api, admin, row, "1.50", active="1")
    assert _menu_price(api, "toppings", "MUSHROOMS") == Decimal("1.50")
    assert api(alice).post("/orders", json=ORDER).status_code == 201


def test_nonsense_prices_are_refused_with_a_clear_message(api, db, admin):
    row = _row(db, PriceKindEnum.DRINK, "CHOCOMEL")
    for bad, expected in [
        ("abc", "valid price"),
        ("", "valid price"),
        ("-1", "between 0"),
        ("999", "between 0"),
        ("NaN", "between 0"),
        ("1.234", "two decimals"),
    ]:
        response = _save(api, admin, row, bad)
        assert response.status_code == 200
        assert expected in response.text, bad
    assert _menu_price(api, "drinks", "CHOCOMEL") == Decimal("2.80")   # nothing changed


# ---------- The log ----------

def test_every_price_change_is_logged(api, db, admin):
    row = _row(db, PriceKindEnum.DRINK, "CHOCOMEL")
    assert "Recent price changes" not in api(admin).get("/admin/prices").text

    _save(api, admin, row, "2.80")          # same price: nothing happens
    assert "Recent price changes" not in api(admin).get("/admin/prices").text

    _save(api, admin, row, "3.10")
    page = api(admin).get("/admin/prices").text
    assert "Recent price changes" in page
    assert "€2.80 → €3.10" in page
    assert "by Admin Tester" in page


# ---------- The JSON routes ----------

def test_json_routes_for_admins(api, db, alice, worker, admin):
    assert api(worker).get("/prices").status_code == 403
    assert api(None).get("/prices").status_code == 401

    rows = api(admin).get("/prices").json()
    assert {"PIZZA", "TOPPING", "DRINK"} == {r["kind"] for r in rows}

    row = _row(db, PriceKindEnum.DRINK, "CHOCOMEL")
    url = f"/prices/{row.id}"

    changed = api(admin).patch(url, json={"price": "3.10", "is_active": True})
    assert changed.status_code == 200 and money(changed.json()["price"]) == Decimal("3.10")

    assert api(admin).patch(url, json={"price": "1.234", "is_active": True}).status_code == 422
    assert api(admin).patch(url, json={"price": "-1", "is_active": True}).status_code == 422
    assert api(alice).patch(url, json={"price": "0.01", "is_active": True}).status_code == 403
    assert _menu_price(api, "drinks", "CHOCOMEL") == Decimal("3.10")