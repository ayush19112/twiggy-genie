"""The REST routes, over HTTP."""

import json
import uuid

import httpx2
import pytest

from app.api import COOKIE

PROFILE = {
    "city": "Bengaluru",
    "address": "12 Test Lane",
    "diet": "veg",
    "allergens": ["peanut"],
    "budget": 5000,
}
EVAL = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}


@pytest.fixture
def http(server):
    with httpx2.Client(base_url=server, timeout=60) as client:
        yield client


def account():
    return {"email": f"{uuid.uuid4().hex}@example.com", "password": "correct horse", **PROFILE}


def cookie_header(response):
    # Sent by hand: this client does not send a Secure cookie over plain http.
    return {"Cookie": f"{COOKIE}={response.cookies[COOKIE]}"}


def eval_headers(http, **changes):
    response = http.post("/api/eval/token", json={**EVAL, **changes})
    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_signup_cookie_profile_and_logout(http):
    signup = http.post("/api/auth/signup", json=account())
    assert signup.status_code == 200
    assert signup.json() == PROFILE
    flags = signup.headers["set-cookie"].lower()
    assert "httponly" in flags and "secure" in flags and "samesite=lax" in flags

    cookie = cookie_header(signup)
    assert http.get("/api/profile", headers=cookie).json() == PROFILE
    assert http.post("/api/auth/logout", headers=cookie).status_code == 204
    assert http.get("/api/profile", headers=cookie).status_code == 401


def test_login(http):
    new = account()
    http.post("/api/auth/signup", json=new)
    login = {"email": new["email"], "password": new["password"]}
    assert http.post("/api/auth/signup", json=new).status_code == 422
    assert http.post("/api/auth/login", json={**login, "password": "wrong"}).status_code == 401
    response = http.post("/api/auth/login", json=login)
    assert http.get("/api/profile", headers=cookie_header(response)).json() == PROFILE


@pytest.mark.parametrize(
    "changes",
    [
        {"email": None},
        {"password": None},
        {"password": "short"},
        {"email": "a\x00@example.com"},
        {"address": " "},
        {"diet": "vegan"},
        {"allergens": ["sesame"]},
        {"city": "Atlantis"},
    ],
    ids=str,
)
def test_bad_signup_is_refused(http, changes):
    assert http.post("/api/auth/signup", json={**account(), **changes}).status_code == 422


def test_signup_needs_email_and_password(http):
    assert http.post("/api/auth/signup", json=PROFILE).status_code == 422


def test_mcp_token_is_separate_from_the_web_session(http):
    cookie = cookie_header(http.post("/api/auth/signup", json=account()))
    token = http.post("/api/auth/mcp-token", headers=cookie).json()["token"]
    http.post("/api/auth/logout", headers=cookie)
    assert http.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).json() == PROFILE


def test_eval_token_contract(http):
    profile = http.get("/api/profile", headers=eval_headers(http, budget=300)).json()
    assert profile == {**EVAL, "budget": 300, "address": "City centre, Bengaluru"}
    assert http.get("/api/profile", headers=eval_headers(http)).json()["budget"] is None
    for bad in ({"diet": "vegan"}, {"allergens": ["nuts"]}, {"city": "Atlantis"}, {"budget": 0}):
        assert http.post("/api/eval/token", json={**EVAL, **bad}).status_code == 422


@pytest.mark.parametrize(
    ("sent", "saved"),
    [
        ({"city": " bengaluru "}, {"city": "Bengaluru"}),
        ({"city": "MUMBAI"}, {"city": "Mumbai"}),
        ({"diet": "Jain"}, {"diet": "jain"}),
        ({"allergens": None}, {"allergens": []}),
    ],
    ids=str,
)
def test_eval_token_is_lenient_about_case_and_null(http, sent, saved):
    profile = http.get("/api/profile", headers=eval_headers(http, **sent)).json()
    assert saved.items() <= profile.items()


def test_validation_errors_do_not_echo_what_was_sent(http):
    for body in (
        {**account(), "password": ["my secret"]},
        {**account(), "password": "my secret", "diet": "vegan"},
        {"password": "my secret"},  # pydantic's "input" would be the whole body
    ):
        response = http.post("/api/auth/signup", json=body)
        assert response.status_code == 422
        assert "my secret" not in response.text
        assert all(error.keys() == {"loc", "msg"} for error in response.json()["detail"])
    # A lone surrogate is valid JSON but cannot be written back as UTF-8.
    for field in ("city", "diet"):
        body = json.dumps({**EVAL, field: "\ud800"})
        headers = {"Content-Type": "application/json"}
        assert http.post("/api/eval/token", content=body, headers=headers).status_code == 422


def test_logout_removes_the_cookie_only_if_it_was_sent(http):
    cookie = cookie_header(http.post("/api/auth/signup", json=account()))
    bearer = eval_headers(http)
    assert "set-cookie" not in http.post("/api/auth/logout", headers=bearer).headers
    assert http.get("/api/profile", headers=bearer).status_code == 401
    assert COOKIE in http.post("/api/auth/logout", headers=cookie).headers["set-cookie"]


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer nope"}, {"Cookie": f"{COOKIE}=nope"}], ids=str
)
def test_no_or_bad_token_is_401(http, headers):
    for path in ("/api/profile", "/api/cart", "/api/orders", "/api/orders/1"):
        assert http.get(path, headers=headers).status_code == 401


def test_a_write_from_a_plain_html_form_is_refused(http):
    # The kind of cross-site request a browser sends without asking us first.
    body = '{"dish_id": "D0001"}'
    headers = {**eval_headers(http), "Content-Type": "text/plain"}
    assert http.post("/api/cart", content=body, headers=headers).status_code == 422


def test_profile_change_moves_the_user(http):
    headers = eval_headers(http)
    new = {**PROFILE, "city": "Pune", "diet": "jain", "allergens": [], "budget": None}
    assert http.put("/api/profile", json=new, headers=headers).json() == new
    assert http.get("/api/profile", headers=headers).json() == new
    # R001 is in Bengaluru, and the user now is not.
    assert http.post("/api/cart", json={"dish_id": "D0001"}, headers=headers).json()[
        "status"
    ] == "wrong_city"
    bad = http.put("/api/profile", json={**new, "city": "Atlantis"}, headers=headers)
    assert bad.status_code == 422
    assert http.get("/api/profile", headers=headers).json() == new


def test_cart_edit_and_refusal(http):
    headers = eval_headers(http)
    cart = http.post("/api/cart", json={"dish_id": "D0001", "quantity": 2}, headers=headers).json()
    assert [(i["dish_id"], i["quantity"]) for i in cart["items"]] == [("D0001", 2)]
    assert http.get("/api/cart", headers=headers).json() == cart

    refused = http.post("/api/cart", json={"dish_id": "D9999"}, headers=headers)
    assert (refused.status_code, refused.json()["status"]) == (200, "not_found")

    edit = {"dish_id": "D0001", "quantity": 0, "mode": "set"}
    assert http.post("/api/cart", json=edit, headers=headers).json()["items"] == []


def test_orders_of_a_new_user(http):
    headers = eval_headers(http)
    assert http.get("/api/orders", headers=headers).json() == []
    assert http.get("/api/orders/1", headers=headers).json()["status"] == "not_found"
    assert http.post("/api/orders/1/cancel", headers=headers).json()["status"] == "not_found"
