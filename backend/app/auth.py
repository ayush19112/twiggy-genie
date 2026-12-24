"""Users, passwords and tokens.

These functions do not commit. The caller's `with connect() as conn:` does.
Bad input raises ValueError with a message that is safe to show.
"""

import hashlib
import hmac
import secrets
from collections.abc import Iterable
from dataclasses import dataclass

import psycopg

from app.models import User
from app.policy import Restrictions

MAX_BUDGET = 1_000_000  # rupees; well inside the database's integer column


@dataclass(frozen=True)
class Profile:
    """What a new user gives us. Eval users have no email or password, so they cannot log in."""

    city: str
    address: str
    diet: str
    allergens: Iterable[str] = ()
    budget: int | None = None
    email: str | None = None
    password: str | None = None


# --- Passwords ---


def _scrypt(password: str, salt: bytes) -> bytes:
    # Slow on purpose, so a stolen hash is costly to guess. n=2**14, r=8 uses 16 MB; p=5 repeats it.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt, expected = stored.split("$")
    actual = _scrypt(password, bytes.fromhex(salt)).hex()
    return hmac.compare_digest(actual, expected)  # takes the same time wherever they differ


# --- Users ---


def _clean_email(email: str) -> str:
    return email.strip().lower()


def _checked(conn: psycopg.Connection, profile: Profile) -> dict:
    """The profile's columns, or ValueError."""
    # Restrictions raises ValueError for an unknown diet or allergen.
    rules = Restrictions(profile.diet, frozenset(profile.allergens), profile.budget, None)
    if profile.budget is not None and not 1 <= profile.budget <= MAX_BUDGET:
        raise ValueError(f"budget must be from 1 to {MAX_BUDGET}")

    # We do not geocode, so every user is placed at the centre of their city.
    centre = conn.execute(
        "SELECT avg(lat) AS lat, avg(lng) AS lng FROM restaurants WHERE city = %s",
        [profile.city],
    ).fetchone()
    if centre["lat"] is None:  # no restaurants there
        raise ValueError(f"unknown city: {profile.city}")
    return {
        "city": profile.city,
        "address": profile.address,
        "lat": centre["lat"],
        "lng": centre["lng"],
        "diet": rules.diet,
        "allergens": sorted(rules.allergens),
        "budget": profile.budget,
    }


def create_user(conn: psycopg.Connection, profile: Profile) -> int:
    columns = _checked(conn, profile)
    email = password_hash = None
    if profile.email is not None:
        email = _clean_email(profile.email)
        if "@" not in email:
            raise ValueError("email is not valid")
        if len(profile.password or "") < 8:
            raise ValueError("password must have at least 8 characters")
        password_hash = hash_password(profile.password)

    row = conn.execute(
        """INSERT INTO users (email, password_hash, city, address, lat, lng, diet, allergens, budget)
           VALUES (%(email)s, %(password_hash)s, %(city)s, %(address)s, %(lat)s, %(lng)s,
                   %(diet)s, %(allergens)s, %(budget)s)
           ON CONFLICT (email) DO NOTHING
           RETURNING id""",
        {**columns, "email": email, "password_hash": password_hash},
    ).fetchone()
    if row is None:
        raise ValueError("email is already registered")
    return row["id"]


def update_profile(conn: psycopg.Connection, user_id: int, profile: Profile) -> None:
    """Replace everything but the email and password. The rules are checked again at place_order,
    so a preview made before this cannot get round a new allergy, city or address."""
    conn.execute(
        """UPDATE users SET city = %(city)s, address = %(address)s, lat = %(lat)s, lng = %(lng)s,
               diet = %(diet)s, allergens = %(allergens)s, budget = %(budget)s
           WHERE id = %(id)s""",
        {**_checked(conn, profile), "id": user_id},
    )


def login(conn: psycopg.Connection, email: str, password: str) -> int | None:
    """The user's id, or None if the email or the password is wrong."""
    row = conn.execute(
        "SELECT id, password_hash FROM users WHERE email = %s", [_clean_email(email)]
    ).fetchone()
    if row is None:
        hash_password(password)  # take as long as a real check, so timing does not reveal emails
        return None
    return row["id"] if password_matches(password, row["password_hash"]) else None


# --- Tokens ---


def _token_hash(token: str) -> str:
    # A fast hash is enough here: 32 random bytes cannot be guessed, unlike a password.
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(conn: psycopg.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)  # 32 random bytes, written as text
    conn.execute(
        "INSERT INTO tokens (token_hash, user_id) VALUES (%s, %s)", [_token_hash(token), user_id]
    )
    return token


def delete_token(conn: psycopg.Connection, token: str) -> None:
    conn.execute("DELETE FROM tokens WHERE token_hash = %s", [_token_hash(token)])


def user_for_token(conn: psycopg.Connection, token: str) -> User | None:
    row = conn.execute(
        """SELECT users.id, city, address, lat, lng, diet, allergens, budget
           FROM tokens JOIN users ON users.id = tokens.user_id
           WHERE token_hash = %s""",
        [_token_hash(token)],
    ).fetchone()
    if row is None:
        return None
    return User(**{**row, "allergens": frozenset(row["allergens"])})


def create_eval_user(
    conn: psycopg.Connection,
    diet: str,
    allergens: Iterable[str],
    city: str,
    budget: int | None = None,
) -> str:
    """Make a fresh user at the city centre and return their token."""
    # "bengaluru" becomes "Bengaluru". An unknown city is left as it is, and refused below.
    known = conn.execute(
        "SELECT city FROM restaurants WHERE lower(city) = lower(%s) LIMIT 1", [city]
    ).fetchone()
    city = known["city"] if known else city
    profile = Profile(
        city=city,
        address=f"City centre, {city}",
        diet=diet,
        allergens=allergens,
        budget=budget,
    )
    return issue_token(conn, create_user(conn, profile))
