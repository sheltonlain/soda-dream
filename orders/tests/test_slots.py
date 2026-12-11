from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone

from orders.models import Order, SlotOverride, StoreHours, StoreSettings
from orders.slots import available_slots
from orders.tests.factories import CartFactory, OrderFactory

# Wednesday 2026-12-09. Times are local (America/Chicago).
TODAY = datetime(2026, 12, 9).date()


def at(hour, minute=0, second=0):
    return timezone.make_aware(datetime.combine(TODAY, time(hour, minute, second)))


def labels(slots):
    return [(timezone.localtime(s.start).strftime("%H:%M"), s.remaining) for s in slots]


@pytest.fixture
def open_2_to_4(db):
    """Open 14:00–16:00 today, 2 orders per slot, 15-minute lead time."""
    StoreSettings.objects.create(min_lead_minutes=15, default_slot_capacity=9)
    return StoreHours.objects.create(
        day_of_week=TODAY.weekday(), open_time=time(14), close_time=time(16), max_orders_per_slot=2
    )


@pytest.mark.django_db
def test_slots_start_at_lead_time_rounded_up_and_hide_full_slots(open_2_to_4):
    # 14:07 + 15 min lead = 14:22, rounded up to 14:30.
    OrderFactory(pickup_time=at(14, 30), status=Order.Status.PLACED)
    OrderFactory(pickup_time=at(14, 30), status=Order.Status.READY)  # 14:30 is now full
    OrderFactory(pickup_time=at(14, 45), status=Order.Status.PREPARING)  # 14:45 has 1 left
    OrderFactory(pickup_time=at(15, 0), status=Order.Status.CANCELLED)  # cancelled doesn't count
    CartFactory(pickup_time=at(15, 0))  # a cart's chosen time doesn't count either

    slots = available_slots(now=at(14, 7, 30))

    # Last slot starts before closing; 16:00 itself isn't a slot.
    assert labels(slots) == [("14:45", 1), ("15:00", 2), ("15:15", 2), ("15:30", 2), ("15:45", 2)]
    # A lead time landing exactly on a slot keeps that slot.
    assert labels(available_slots(now=at(13, 45)))[:1] == [("14:00", 2)]


@pytest.mark.django_db
def test_overrides_reduce_close_and_extend_slots_inside_their_window(open_2_to_4):
    def override(start, end, max_orders):
        SlotOverride.objects.create(date=TODAY, start_time=start, end_time=end, max_orders=max_orders, reason="test")

    override(time(14, 0), time(14, 30), 1)  # rush: 1 per slot for 14:00 and 14:15
    override(time(14, 30), time(15, 0), 0)  # closed: 14:30 and 14:45
    override(time(15, 45), time(16, 30), 3)  # stays open late: 15:45, 16:00, 16:15 take 3
    OrderFactory(pickup_time=at(14, 15), status=Order.Status.PLACED)  # existing booking fills the reduced slot

    slots = available_slots(now=at(13, 0))

    assert labels(slots) == [
        ("14:00", 1),
        ("15:00", 2),
        ("15:15", 2),
        ("15:30", 2),
        ("15:45", 3),
        ("16:00", 3),
        ("16:15", 3),
    ]


@pytest.mark.django_db
def test_next_opening_is_the_first_open_slot_on_a_later_day(open_2_to_4):
    from orders.slots import next_opening

    # No hours on other days: the next opening is the same weekday next week.
    next_week = timezone.make_aware(datetime.combine(TODAY + timedelta(days=7), time(14)))
    assert next_opening(now=at(15, 50)) == next_week
    StoreHours.objects.create(
        day_of_week=(TODAY.weekday() + 2) % 7, open_time=time(7), close_time=time(9), max_orders_per_slot=2
    )
    SlotOverride.objects.create(
        date=TODAY + timedelta(days=2), start_time=time(7), end_time=time(8), max_orders=0, reason="Late start"
    )

    expected = timezone.make_aware(datetime.combine(TODAY + timedelta(days=2), time(8)))
    assert next_opening(now=at(15, 50)) == expected


@pytest.mark.django_db
def test_tomorrow_is_bookable_from_opening_with_its_own_capacity(open_2_to_4):
    tomorrow = TODAY + timedelta(days=1)
    StoreHours.objects.create(
        day_of_week=tomorrow.weekday(), open_time=time(7), close_time=time(8), max_orders_per_slot=2
    )
    SlotOverride.objects.create(date=tomorrow, start_time=time(7, 45), end_time=time(8), max_orders=0, reason="test")
    OrderFactory(pickup_time=timezone.make_aware(datetime.combine(tomorrow, time(7))))

    slots = available_slots(now=at(15, 50))  # nothing left today

    assert [(timezone.localtime(s.start).date(), *label) for s, label in zip(slots, labels(slots), strict=True)] == [
        (tomorrow, "07:00", 1),
        (tomorrow, "07:15", 2),
        (tomorrow, "07:30", 2),
    ]
    # Never further ahead than tomorrow.
    assert all(timezone.localtime(s.start).date() <= tomorrow for s in available_slots(now=at(13, 0)))


@pytest.mark.django_db
def test_override_clean_rejects_overlaps_on_the_same_date_only():
    from django.core.exceptions import ValidationError

    existing = SlotOverride.objects.create(date=TODAY, start_time=time(15), end_time=time(16), max_orders=0, reason="x")

    def candidate(start, end, day=TODAY):
        return SlotOverride(date=day, start_time=start, end_time=end, max_orders=1, reason="y")

    for start, end in [(time(14, 30), time(15, 15)), (time(15, 15), time(15, 30)), (time(15, 45), time(17))]:
        with pytest.raises(ValidationError, match="overlaps"):
            candidate(start, end).full_clean()
    candidate(time(14), time(15)).full_clean()  # touching the start is fine
    candidate(time(16), time(17)).full_clean()  # touching the end is fine
    candidate(time(15), time(16), day=TODAY + timedelta(days=1)).full_clean()  # another date
    existing.max_orders = 2
    existing.full_clean()  # editing an override doesn't clash with itself
