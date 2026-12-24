import pytest
from conftest import check_is_test_database

from app.seed import check_dishes, read_dataset, seed

GOOD = {"id": "D1", "veg_type": "veg", "allergens": ["dairy"]}


def test_the_real_dataset_passes():
    restaurants, dishes = read_dataset()
    check_dishes(dishes)
    assert (len(restaurants), len(dishes)) == (120, 3000)


@pytest.mark.parametrize(
    "change",
    [
        {"allergens": ["dairy", "peanuts"]},
        {"allergens": ["Dairy"]},
        {"veg_type": "vegan"},
        {"veg_type": None},
    ],
)
def test_bad_dish_is_rejected_by_id(change):
    with pytest.raises(ValueError, match="D2"):
        check_dishes([GOOD, {**GOOD, "id": "D2", **change}])


def test_refuses_a_database_not_named_test():
    check_is_test_database("postgresql://u:secret@host/shop_test?sslmode=require")
    for name in ("shop", "shop_test_old", ""):
        with pytest.raises(RuntimeError) as error:
            check_is_test_database(f"postgresql://u:secret@host/{name}")
        assert "secret" not in str(error.value)


def test_seeding_again_repairs_rows_and_adds_none(conn):
    conn.execute("UPDATE dishes SET price = 1 WHERE id = 'D0001'")
    seed(conn, *read_dataset())
    row = conn.execute(
        """SELECT (SELECT count(*) FROM restaurants) AS restaurants,
                  (SELECT count(*) FROM dishes) AS dishes,
                  (SELECT price FROM dishes WHERE id = 'D0001') AS price"""
    ).fetchone()
    assert row == {"restaurants": 120, "dishes": 3000, "price": 343}
