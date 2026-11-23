def test_home_invites_visitors_to_sign_in(api):
    response = api(None).get("/")
    assert response.status_code == 200
    assert "Continue with Google" in response.text


def test_home_sends_logged_in_users_to_welcome(api, alice):
    response = api(alice).get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/welcome"


def test_welcome_needs_a_login(api):
    response = api(None).get("/welcome", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_welcome_shows_tiles_that_fit_the_role(api, alice, worker, admin):
    customer_page = api(alice).get("/welcome").text
    assert "Hi, Alice" in customer_page
    assert "Order pizza" in customer_page
    assert "Order queue" not in customer_page
    assert "People and roles" not in customer_page

    worker_page = api(worker).get("/welcome").text
    assert "Order queue" in worker_page
    assert "People and roles" not in worker_page

    admin_page = api(admin).get("/welcome").text
    assert "People and roles" in admin_page
    assert "Prices" in admin_page