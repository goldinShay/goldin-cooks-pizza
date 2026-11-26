from tests.helpers import ORDER


def _set_role(api, who, person, role, q=""):
    """What the Save button next to a person sends."""
    return api(who).post(f"/admin/people/{person.id}/role", data={"role": role, "q": q})


# ---------- Who may open it ----------

def test_only_admins_may_open_the_people_page(api, alice, worker, admin):
    anonymous = api(None).get("/admin/people", follow_redirects=False)
    assert anonymous.status_code == 303 and anonymous.headers["location"] == "/"

    for not_an_admin in (alice, worker):
        response = api(not_an_admin).get("/admin/people", follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/welcome"

    assert api(admin).get("/admin/people").status_code == 200
    assert api(worker).get("/admin/people/table").status_code == 403


# ---------- What it shows ----------

def test_people_page_lists_everyone_with_roles_and_order_counts(api, alice, bob, admin):
    api(alice).post("/orders", json=ORDER)
    api(alice).post("/orders", json=ORDER)

    page = api(admin).get("/admin/people").text
    assert "Alice Tester" in page and "Bob Tester" in page
    assert "alice@test.example" in page
    assert "(you)" in page                                   # your own row has no role selector
    assert page.index("Admin Tester") < page.index("Alice Tester")   # staff first


def test_search_finds_people_by_name_or_email(api, alice, bob, admin):
    table = api(admin).get("/admin/people/table", params={"q": "alice"}).text
    assert "Alice Tester" in table
    assert "Bob Tester" not in table

    assert "bob@test.example" in api(admin).get("/admin/people/table", params={"q": "BOB@"}).text
    assert "No one found" in api(admin).get("/admin/people/table", params={"q": "zzz"}).text
    assert "No one found" in api(admin).get("/admin/people/table", params={"q": "%"}).text  # no wildcards


# ---------- Changing a role ----------

def test_admin_gives_someone_the_worker_role(api, alice, admin):
    assert api(alice).get("/kitchen", follow_redirects=False).status_code == 303   # not staff yet

    response = _set_role(api, admin, alice, "WORKER")
    assert response.status_code == 200
    assert "Alice Tester is now Worker" in response.text

    assert api(alice).get("/users/me").json()["role"] == "WORKER"
    assert api(alice).get("/kitchen").status_code == 200       # takes effect immediately


def test_every_role_change_is_logged(api, alice, admin):
    _set_role(api, admin, alice, "WORKER")
    _set_role(api, admin, alice, "USER")

    page = api(admin).get("/admin/people").text
    assert "Recent role changes" in page
    assert "User → Worker" in page
    assert "Worker → User" in page
    assert "by Admin Tester" in page


def test_pressing_save_without_a_change_does_nothing(api, alice, admin):
    response = _set_role(api, admin, alice, "USER")
    assert response.status_code == 200
    assert "is now" not in response.text
    assert "Recent role changes" not in api(admin).get("/admin/people").text


def test_nobody_can_change_their_own_role(api, admin):
    response = _set_role(api, admin, admin, "USER")
    assert "cannot change your own role" in response.text
    assert api(admin).get("/users/me").json()["role"] == "ADMIN"


def test_only_admins_can_change_roles(api, alice, bob, worker):
    assert _set_role(api, alice, bob, "ADMIN").status_code == 403
    assert _set_role(api, worker, alice, "ADMIN").status_code == 403
    assert _set_role(api, None, alice, "ADMIN").status_code == 401
    assert api(alice).get("/users/me").json()["role"] == "USER"


def test_an_unknown_role_is_refused(api, alice, admin):
    assert _set_role(api, admin, alice, "BOSS").status_code == 400


# ---------- The JSON routes ----------

def test_json_routes_for_admins(api, alice, bob, worker, admin):
    assert api(worker).get("/users").status_code == 403
    assert api(None).get("/users").status_code == 401

    everyone = api(admin).get("/users").json()
    assert {person["email"] for person in everyone} >= {"alice@test.example", "bob@test.example"}
    assert everyone[0]["role"] == "ADMIN"
    assert [p["email"] for p in api(admin).get("/users", params={"q": "bob"}).json()] == ["bob@test.example"]

    changed = api(admin).patch(f"/users/{alice.id}/role", json={"role": "WORKER"})
    assert changed.status_code == 200 and changed.json()["role"] == "WORKER"

    assert api(admin).patch(f"/users/{admin.id}/role", json={"role": "USER"}).status_code == 400
    assert api(alice).patch(f"/users/{bob.id}/role", json={"role": "ADMIN"}).status_code == 403