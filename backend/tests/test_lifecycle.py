from datetime import datetime, timedelta, timezone

import pytest

from app.lifecycle import can_cancel, status_at

PLACED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "seconds, status",
    [
        (0, "PLACED"),
        (119, "PLACED"),
        (120, "ACCEPTED"),
        (180, "PREPARING"),
        (300, "OUT_FOR_DELIVERY"),
        (479, "OUT_FOR_DELIVERY"),
        (480, "DELIVERED"),
    ],
)
def test_status_at(seconds, status):
    assert status_at(PLACED_AT, PLACED_AT + timedelta(seconds=seconds)) == status


def test_cancelled_order_stays_cancelled():
    later = PLACED_AT + timedelta(seconds=1000)
    assert status_at(PLACED_AT, later, cancelled_at=PLACED_AT) == "CANCELLED"


def test_durations_can_be_changed():
    now = PLACED_AT + timedelta(seconds=4)
    assert status_at(PLACED_AT, now, durations=(1, 1, 1, 1)) == "DELIVERED"


@pytest.mark.parametrize(
    "status, allowed",
    [
        ("PLACED", True),
        ("ACCEPTED", True),
        ("PREPARING", False),
        ("OUT_FOR_DELIVERY", False),
        ("DELIVERED", False),
        ("CANCELLED", False),
    ],
)
def test_can_cancel(status, allowed):
    assert can_cancel(status) == allowed


@pytest.mark.parametrize("durations", [(120, 60, 120), (120, 60, 120, 180, 60)])
def test_wrong_number_of_durations_is_rejected(durations):
    with pytest.raises(ValueError):
        status_at(PLACED_AT, PLACED_AT, durations=durations)
