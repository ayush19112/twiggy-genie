import hashlib

import pytest

from app import auth
from app.auth import Profile

PROFILE = Profile(
    email=" Asha@Example.com ",
    password="correct horse",
    city="Pune",
    address="12 Test Lane",
    diet="veg",
    allergens=frozenset({"peanut"}),
    budget=500,
)


def test_password_hash_is_salted_and_checks():
    first, second = auth.hash_password("correct horse"), auth.hash_password("correct horse")
    assert first != second
    assert "correct horse" not in first
    assert auth.password_matches("correct horse", first)
    assert not auth.password_matches("wrong horse", first)


def test_token_round_trip_and_only_its_hash_is_stored(conn):
    user_id = auth.create_user(conn, PROFILE)
    token = auth.issue_token(conn, user_id)

    user = auth.user_for_token(conn, token)
    assert (user.id, user.city, user.address) == (user_id, "Pune", "12 Test Lane")
    assert (user.diet, user.allergens, user.budget) == ("veg", frozenset({"peanut"}), 500)
    assert auth.user_for_token(conn, token + "x") is None

    row = conn.execute("SELECT * FROM tokens WHERE user_id = %s", [user_id]).fetchone()
    assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert token not in str(row)


def test_login(conn):
    user_id = auth.create_user(conn, PROFILE)
    assert auth.login(conn, "asha@example.com", "correct horse") == user_id
    assert auth.login(conn, "asha@example.com", "wrong horse") is None
    assert auth.login(conn, "nobody@example.com", "correct horse") is None
    with pytest.raises(ValueError, match="already registered"):
        auth.create_user(conn, PROFILE)


def test_eval_user_is_at_the_city_centre_with_no_budget(conn):
    token = auth.create_eval_user(conn, "jain", ["soy", "egg"], "Mumbai")
    user = auth.user_for_token(conn, token)
    assert (user.diet, user.allergens, user.budget) == ("jain", frozenset({"soy", "egg"}), None)
    centre = conn.execute(
        "SELECT avg(lat) AS lat, avg(lng) AS lng FROM restaurants WHERE city = 'Mumbai'"
    ).fetchone()
    assert (user.lat, user.lng) == pytest.approx((centre["lat"], centre["lng"]))


def test_same_eval_call_twice_makes_two_users(conn):
    first, second = (auth.create_eval_user(conn, "veg", ["soy"], "Pune", 300) for _ in range(2))
    assert first != second
    assert auth.user_for_token(conn, first).id != auth.user_for_token(conn, second).id


@pytest.mark.parametrize(
    ("diet", "allergens", "city", "budget", "message"),
    [
        ("vegan", [], "Pune", None, "unknown diet"),
        ("veg", ["sesame"], "Pune", None, "unknown allergens: sesame"),
        ("veg", [], "Atlantis", None, "unknown city"),
        ("veg", [], "Pune", 0, "budget"),
        ("veg", [], "Pune", 1_000_001, "budget"),
        ("veg", [], "Pune", 2**31, "budget"),
    ],
)
def test_bad_profile_is_rejected(conn, diet, allergens, city, budget, message):
    with pytest.raises(ValueError, match=message):
        auth.create_eval_user(conn, diet, allergens, city, budget)
