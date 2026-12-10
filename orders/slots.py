"""Pickup slots: 15-minute slots for today and tomorrow, built from StoreHours and adjusted by SlotOverrides."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.utils import timezone

from .models import SLOT_MINUTES, Order, SlotOverride, StoreHours, StoreSettings

SLOT = timedelta(minutes=SLOT_MINUTES)
BOOKING_DAYS = 2  # today and tomorrow

# Orders that take up a pickup slot. Carts and cancelled orders don't.
BOOKED_STATUSES = (Order.Status.PLACED, Order.Status.PREPARING, Order.Status.READY)


@dataclass(frozen=True)
class Slot:
    start: datetime  # timezone-aware
    remaining: int  # orders this slot can still take


def local_now():
    """The current local time. Tests replace this to freeze the clock."""
    return timezone.localtime()


def _aware(day, clock):
    return timezone.make_aware(datetime.combine(day, clock))


def _floor_to_slot(moment):
    """The start of the slot `moment` falls in."""
    return moment.replace(minute=moment.minute - moment.minute % SLOT_MINUTES, second=0, microsecond=0)


def _round_up_to_slot(moment):
    """The first slot boundary at or after `moment`."""
    floor = _floor_to_slot(moment)
    return floor if floor == moment else floor + SLOT


def day_capacities(day, settings_row):
    """{slot start: capacity} for every slot on `day`, ignoring bookings and lead time."""
    capacities = {}
    hours = StoreHours.objects.filter(day_of_week=day.weekday()).first()
    if hours:
        capacity = hours.max_orders_per_slot
        if capacity is None:
            capacity = settings_row.default_slot_capacity
        start, end = _aware(day, hours.open_time), _aware(day, hours.close_time)
        while start < end:
            capacities[start] = capacity
            start += SLOT
    # Overrides replace the capacity inside their window, adding slots outside regular hours.
    for override in SlotOverride.objects.filter(date=day):
        start, end = _aware(day, override.start_time), _aware(day, override.end_time)
        while start < end:
            capacities[start] = override.max_orders
            start += SLOT
    return capacities


def available_slots(now=None):
    """Open pickup slots with room left for today and tomorrow, earliest first.

    The lead time only matters today; tomorrow is bookable from opening.
    """
    now = timezone.localtime(now) if now else local_now()
    settings_row = StoreSettings.load()
    earliest = _round_up_to_slot(now + timedelta(minutes=settings_row.min_lead_minutes))

    capacities = {}
    for offset in range(BOOKING_DAYS):
        capacities |= day_capacities(now.date() + timedelta(days=offset), settings_row)
    booked = Counter(
        Order.objects.filter(status__in=BOOKED_STATUSES, pickup_time__in=list(capacities)).values_list(
            "pickup_time", flat=True
        )
    )
    slots = []
    for start in sorted(capacities):
        remaining = capacities[start] - booked[start]
        if start >= earliest and remaining > 0:
            slots.append(Slot(start=start, remaining=remaining))
    return slots


def is_open_now(now=None):
    """True while the store is inside a slot today (regular hours or an override window), even a paused one."""
    now = timezone.localtime(now) if now else local_now()
    return _floor_to_slot(now) in day_capacities(now.date(), StoreSettings.load())


def next_opening(now=None, days_ahead=7):
    """The first slot with capacity after tomorrow, for the 'no pickup times' message. None if none within a week."""
    now = timezone.localtime(now) if now else local_now()
    settings_row = StoreSettings.load()
    for offset in range(BOOKING_DAYS, BOOKING_DAYS + days_ahead):
        capacities = day_capacities(now.date() + timedelta(days=offset), settings_row)
        open_starts = sorted(start for start, capacity in capacities.items() if capacity > 0)
        if open_starts:
            return open_starts[0]
    return None
