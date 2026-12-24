"""The REST routes under /api, for the web app and the eval token.

Commerce answers come back as 200 with a `status`, the same as over MCP: a refusal such as
"dish_blocked" is an answer, not an HTTP error. HTTP errors are for 401 (who are you?) and
422 (bad input).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, BeforeValidator, StringConstraints

from app import auth, commerce
from app.db import connect
from app.models import User
from app.policy import Allergen, Diet
from app.results import CartResult, Order, OrderResult

COOKIE = "twiggy_token"
COOKIE_SECONDS = 30 * 24 * 3600

router = APIRouter(prefix="/api")

# Not blank, not huge, and no NUL, which Postgres cannot store.
Text = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00]*$"),
]


class EvalUser(BaseModel):
    """Lenient about case and null, because we do not control the tests that send it."""

    diet: Annotated[Diet, BeforeValidator(lambda v: v.strip().lower() if type(v) is str else v)]
    allergens: Annotated[list[Allergen], BeforeValidator(lambda v: [] if v is None else v)]
    city: Text
    budget: int | None = None


class ProfileData(BaseModel):
    city: Text
    address: Text
    diet: Diet
    allergens: list[Allergen]
    budget: int | None = None


class Credentials(BaseModel):
    email: Text
    password: Annotated[str, StringConstraints(max_length=300)]


class Signup(ProfileData, Credentials):
    pass


class CartEdit(BaseModel):
    dish_id: str
    quantity: int = 1
    mode: Literal["add", "set"] = "add"
    replace_cart: bool = False


class Token(BaseModel):
    token: str


# --- Who is calling ---


def read_token(request: Request) -> str:
    """From the Authorization header, or else the web app's cookie."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer":
        return token
    return request.cookies.get(COOKIE, "")


@contextmanager
def signed_in(request: Request) -> Iterator[tuple[psycopg.Connection, User]]:
    """One transaction as the caller. It commits when the `with` block ends."""
    with connect() as conn:
        user = auth.user_for_token(conn, read_token(request))
        if user is None:
            raise HTTPException(401, "sign in first", {"WWW-Authenticate": "Bearer"})
        yield conn, user


@contextmanager
def bad_input_is_422() -> Iterator[None]:
    """auth raises ValueError with a message that is safe to show."""
    try:
        yield
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


def set_cookie(response: Response, token: str) -> None:
    # httponly: page scripts cannot read it. SameSite=Lax is the CSRF defence: browsers do not
    # send it with another site's POST, PUT or DELETE. So no GET route may change anything.
    response.set_cookie(
        COOKIE, token, max_age=COOKIE_SECONDS, httponly=True, secure=True, samesite="lax"
    )


def profile_of(user: User) -> ProfileData:
    return ProfileData(
        city=user.city,
        address=user.address,
        diet=user.diet,
        allergens=sorted(user.allergens),
        budget=user.budget,
    )


# --- Accounts ---


@router.post("/auth/signup")
def signup(body: Signup, response: Response) -> ProfileData:
    with bad_input_is_422(), connect() as conn:
        token = auth.issue_token(conn, auth.create_user(conn, auth.Profile(**body.model_dump())))
        user = auth.user_for_token(conn, token)
    set_cookie(response, token)
    return profile_of(user)


@router.post("/auth/login")
def login(body: Credentials, response: Response) -> ProfileData:
    with connect() as conn:
        user_id = auth.login(conn, body.email, body.password)
        if user_id is None:
            raise HTTPException(401, "wrong email or password")
        token = auth.issue_token(conn, user_id)
        user = auth.user_for_token(conn, token)
    set_cookie(response, token)
    return profile_of(user)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    with connect() as conn:
        auth.delete_token(conn, read_token(request))
    if COOKIE in request.cookies:
        response.delete_cookie(COOKIE, httponly=True, secure=True, samesite="lax")


@router.post("/auth/mcp-token")
def mcp_token(request: Request) -> Token:
    """A token to paste into an MCP client. It is not the web session's, so logout keeps it."""
    with signed_in(request) as (conn, user):
        return Token(token=auth.issue_token(conn, user.id))


@router.post("/eval/token")
def eval_token(body: EvalUser) -> Token:
    """For the competition's tests: a fresh user and their token. Open to anyone, by contract."""
    with bad_input_is_422(), connect() as conn:
        return Token(token=auth.create_eval_user(conn, **body.model_dump()))


@router.get("/profile")
def get_profile(request: Request) -> ProfileData:
    with signed_in(request) as (_, user):
        return profile_of(user)


@router.put("/profile")
def put_profile(request: Request, body: ProfileData) -> ProfileData:
    """Replaces the whole profile: a budget left out means no cap."""
    with bad_input_is_422(), signed_in(request) as (conn, user):
        auth.update_profile(conn, user.id, auth.Profile(**body.model_dump()))
    return body


# --- Cart and orders ---


@router.get("/cart")
def get_cart(request: Request) -> CartResult:
    with signed_in(request) as (conn, user):
        return commerce.view_cart(conn, user)


@router.post("/cart")
def edit_cart(request: Request, body: CartEdit) -> CartResult:
    with signed_in(request) as (conn, user):
        return commerce.add_to_cart(conn, user, **body.model_dump())


@router.delete("/cart/restrictions")
def clear_restrictions(request: Request) -> CartResult:
    """The user takes back what they asked for ("no dairy"). Never an MCP tool: a model must
    not be able to loosen a rule."""
    with signed_in(request) as (conn, user):
        return commerce.clear_restrictions(conn, user)


@router.get("/orders")
def list_orders(request: Request) -> list[Order]:
    """The latest 20, newest first."""
    with signed_in(request) as (conn, user):
        return commerce.list_orders(conn, user)


@router.get("/orders/{order_id}")
def track_order(request: Request, order_id: int) -> OrderResult:
    with signed_in(request) as (conn, user):
        return commerce.track_order(conn, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(request: Request, order_id: int) -> OrderResult:
    with signed_in(request) as (conn, user):
        return commerce.cancel_order(conn, user, order_id)
