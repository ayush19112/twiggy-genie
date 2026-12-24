"""Create the tables and load the dataset. Safe to run again.

From backend/: uv run --env-file .env python -m app.seed
"""

import json
from pathlib import Path

import psycopg

from app.db import connect
from app.policy import ALLERGENS

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
DATA_DIR = Path(__file__).parents[2] / "data"

# A row that is already there is updated, so running this again adds nothing.
UPSERT_RESTAURANT = """
    INSERT INTO restaurants (id, name, city, cuisine, description, lat, lng, rating,
                             open_hours, is_open, price_band)
    VALUES (%(id)s, %(name)s, %(city)s, %(cuisine)s, %(description)s, %(lat)s, %(lng)s,
            %(rating)s, %(open_hours)s, %(is_open)s, %(price_band)s)
    ON CONFLICT (id) DO UPDATE SET
        name = EXCLUDED.name, city = EXCLUDED.city, cuisine = EXCLUDED.cuisine,
        description = EXCLUDED.description, lat = EXCLUDED.lat, lng = EXCLUDED.lng,
        rating = EXCLUDED.rating, open_hours = EXCLUDED.open_hours,
        is_open = EXCLUDED.is_open, price_band = EXCLUDED.price_band
"""
UPSERT_DISH = """
    INSERT INTO dishes (id, restaurant_id, name, veg_type, jain_friendly, spice_level,
                        allergens, price, prep_minutes, rating)
    VALUES (%(id)s, %(restaurant_id)s, %(name)s, %(veg_type)s, %(jain_friendly)s,
            %(spice_level)s, %(allergens)s, %(price)s, %(prep_minutes)s, %(rating)s)
    ON CONFLICT (id) DO UPDATE SET
        restaurant_id = EXCLUDED.restaurant_id, name = EXCLUDED.name,
        veg_type = EXCLUDED.veg_type, jain_friendly = EXCLUDED.jain_friendly,
        spice_level = EXCLUDED.spice_level, allergens = EXCLUDED.allergens,
        price = EXCLUDED.price, prep_minutes = EXCLUDED.prep_minutes, rating = EXCLUDED.rating
"""


def read_dataset() -> tuple[list[dict], list[dict]]:
    """(restaurants, dishes)"""
    restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
    return restaurants, dishes


def check_dishes(dishes: list[dict]) -> None:
    """Refuse a tag the rules do not know: a typo would let a blocked dish through."""
    for dish in dishes:
        unknown = set(dish["allergens"]) - ALLERGENS
        if unknown:
            raise ValueError(f"dish {dish['id']}: unknown allergens {sorted(unknown)}")
        if dish["veg_type"] not in ("veg", "egg", "nonveg"):
            raise ValueError(f"dish {dish['id']}: unknown veg_type {dish['veg_type']!r}")


def apply_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))


def seed(conn: psycopg.Connection, restaurants: list[dict], dishes: list[dict]) -> None:
    check_dishes(dishes)
    with conn.cursor() as cursor:
        cursor.executemany(UPSERT_RESTAURANT, restaurants)
        cursor.executemany(UPSERT_DISH, dishes)


def main() -> None:
    # One transaction: if anything fails, nothing is changed.
    with connect("DATABASE_URL_DIRECT") as conn:
        apply_schema(conn)
        seed(conn, *read_dataset())
        for table in ("restaurants", "dishes"):
            row = conn.execute(f"SELECT count(*) AS rows FROM {table}").fetchone()
            print(f"{table}: {row['rows']}")


if __name__ == "__main__":
    main()
