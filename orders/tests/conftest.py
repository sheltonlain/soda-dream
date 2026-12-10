from datetime import time

import pytest

from orders.models import StoreHours, StoreSettings
from orders.tests.test_slots import TODAY, at


@pytest.fixture
def clock(monkeypatch):
    """Freeze 'now' for the slot code and views. Starts at 14:07 today; set clock.now to move it."""

    class Clock:
        now = at(14, 7)

    def fake_now():
        return Clock.now

    monkeypatch.setattr("orders.slots.local_now", fake_now)
    monkeypatch.setattr("orders.views.local_now", fake_now)
    return Clock


@pytest.fixture
def shop(db, clock):
    """Open 14:00–16:00 today and 07:00–21:00 tomorrow, 2 orders per slot."""
    StoreSettings.objects.create(min_lead_minutes=15)
    StoreHours.objects.create(
        day_of_week=TODAY.weekday(), open_time=time(14), close_time=time(16), max_orders_per_slot=2
    )
    tomorrow = (TODAY.weekday() + 1) % 7
    StoreHours.objects.create(day_of_week=tomorrow, open_time=time(7), close_time=time(21), max_orders_per_slot=2)
