from tests.helpers import ORDER, pay_order

PROFILE = {
    "first_name": "Alice",
    "middle_name": "",
    "last_name": "Tester",
    "username": "",
    "phone_number": "0612345678",
    "date_of_birth": "1990-04-23",
    "street": "Main Street",
    "house_number": "12",
    "house_number_suffix": "B",
    "postal_code": "1234 AB",
    "city": "Amsterdam",
}


def _new_order(api, user):
    return api(user).post("/orders", json=ORDER).json()


# ---------- My orders ----------

def test_my_orders_needs_a_login(api):
    response = api(None).get("/my/orders", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_my_orders_starts_empty_with_a_friendly_message(api, alice):
    page = api(alice).get("/my/orders").text
    assert "not ordered anything yet" in page
    assert "/order/new" in page


def test_my_orders_lists_only_my_orders_newest_first(api, alice, bob):
    first = _new_order(api, alice)
    second = _new_order(api, alice)
    strangers = _new_order(api, bob)

    page = api(alice).get("/my/orders").text
    assert first["order_number"] in page
    assert second["order_number"] in page
    assert strangers["order_number"] not in page
    assert page.index(second["order_number"]) < page.index(first["order_number"])
    assert f"/track/{first['id']}" in page          # every row links to the tracking page
    assert "Mushrooms" in page and "Chocomel" in page
    assert "€14.30" in page


def test_my_orders_shows_where_each_order_stands(api, alice, worker):
    unpaid = _new_order(api, alice)
    assert "Not paid yet" in api(alice).get("/my/orders").text

    pay_order(api, alice, unpaid["id"])
    assert "Order received" in api(alice).get("/my/orders").text

    for status in ("IN_PROGRESS", "READY", "CLOSED"):
        api(worker).patch(f"/orders/{unpaid['id']}/status", json={"status": status})
    assert "Picked up" in api(alice).get("/my/orders").text


# ---------- Edit profile ----------

def test_profile_page_shows_my_details(api, alice):
    assert api(None).get("/profile", follow_redirects=False).status_code == 303

    page = api(alice).get("/profile").text
    assert 'value="Alice"' in page
    assert "alice@test.example" in page                 # the email is shown, but cannot be edited
    assert 'name="email"' not in page


def test_saving_the_profile(api, alice):
    data = dict(PROFILE, street="  Canal Street  ", phone_number="")
    response = api(alice).post("/profile", data=data, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/profile?saved=1"

    me = api(alice).get("/users/me").json()
    assert me["street"] == "Canal Street"                # spaces trimmed
    assert me["phone_number"] is None                    # empty means "no value"
    assert me["date_of_birth"] == "1990-04-23"
    assert me["city"] == "Amsterdam"

    assert "Your profile is saved" in api(alice).get("/profile?saved=1").text


def test_the_name_cannot_be_emptied(api, alice):
    response = api(alice).post("/profile", data=dict(PROFILE, first_name=" "))
    assert response.status_code == 400
    assert "first name cannot be empty" in response.text
    assert api(alice).get("/users/me").json()["first_name"] == "Alice"


def test_a_broken_date_is_explained(api, alice):
    response = api(alice).post("/profile", data=dict(PROFILE, date_of_birth="banana"))
    assert response.status_code == 400
    assert "1990-04-23" in response.text
    assert 'value="banana"' in response.text             # what you typed is not lost


def test_a_username_can_only_be_taken_once(api, alice, bob):
    assert api(bob).post("/profile", data=dict(PROFILE, username="pizzafan"), follow_redirects=False).status_code == 303

    response = api(alice).post("/profile", data=dict(PROFILE, username="pizzafan"))
    assert response.status_code == 400
    assert "already taken" in response.text


def test_nobody_can_promote_themselves_through_the_form(api, alice):
    api(alice).post("/profile", data=dict(PROFILE, role="ADMIN", email="boss@example.com"), follow_redirects=False)
    me = api(alice).get("/users/me").json()
    assert me["role"] == "USER"
    assert me["email"] == "alice@test.example"


def test_the_json_profile_route_still_works(api, alice, bob):
    assert api(alice).patch("/users/me", json={"city": "Utrecht"}).json()["city"] == "Utrecht"
    assert api(alice).patch("/users/me", json={"first_name": ""}).status_code == 400

    api(bob).patch("/users/me", json={"username": "taken"})
    assert api(alice).patch("/users/me", json={"username": "taken"}).status_code == 409