from datetime import datetime

# Each stage lasts its number of seconds in `durations`; after the last one comes DELIVERED.
STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY")


def status_at(
    placed_at: datetime,
    now: datetime,
    cancelled_at: datetime | None = None,
    durations: tuple[int, int, int, int] = (120, 60, 120, 180),
) -> str:
    """Order status computed from timestamps; nothing has to run in the background."""
    # list() checks the whole pairing now, so a wrong-length durations always raises ValueError.
    stages = list(zip(STAGES, durations, strict=True))
    if cancelled_at is not None:
        return "CANCELLED"
    elapsed = (now - placed_at).total_seconds()
    stage_end = 0
    for stage, seconds in stages:
        stage_end += seconds
        if elapsed < stage_end:
            return stage
    return "DELIVERED"


def can_cancel(status: str) -> bool:
    return status in ("PLACED", "ACCEPTED")
