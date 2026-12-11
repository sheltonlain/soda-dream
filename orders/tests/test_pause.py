from datetime import time, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from orders.models import SlotOverride, StoreHours
from orders.services import pause_online_orders_today
from orders.slots import available_slots
from orders.tests.test_slots import TODAY, at


@pytest.mark.django_db
def test_pause_closes_the_rest_of_today_but_keeps_tomorrow(shop, admin_user):
    override = pause_online_orders_today(admin_user, now=at(14, 7))

    # From the start of the current slot (14:00) to closing (16:00), 0 orders per slot.
    assert (override.date, override.start_time, override.end_time) == (TODAY, time(14), time(16))
    assert override.max_orders == 0
    assert override.created_by == admin_user
    slots = available_slots(now=at(14, 7))
    assert slots, "tomorrow should still be bookable"
    assert all(s.start.date() == TODAY + timedelta(days=1) for s in slots)


@pytest.mark.django_db
def test_pause_trims_the_override_in_progress_and_replaces_later_ones_today(shop, admin_user):
    def override(day, start, end, max_orders, reason):
        return SlotOverride.objects.create(
            date=day, start_time=start, end_time=end, max_orders=max_orders, reason=reason
        )

    override(TODAY, time(11), time(12), 3, "Morning event")  # already over: untouched
    override(TODAY, time(13, 30), time(14, 30), 5, "Rush")  # in progress at 14:07: trimmed to 14:00
    override(TODAY, time(15), time(15, 30), 1, "Short staffed")  # later today: replaced by the pause
    override(TODAY, time(16), time(17), 3, "Open late")  # later today: replaced, and the pause runs to 17:00
    tomorrow = TODAY + timedelta(days=1)
    override(tomorrow, time(7), time(8), 0, "Late start")  # another day: untouched

    pause_online_orders_today(admin_user, now=at(14, 7))

    remaining = [
        (o.date, o.start_time, o.end_time, o.max_orders, o.reason)
        for o in SlotOverride.objects.order_by("date", "start_time")
    ]
    assert remaining == [
        (TODAY, time(11), time(12), 3, "Morning event"),
        (TODAY, time(13, 30), time(14), 5, "Rush"),
        (TODAY, time(14), time(17), 0, "Online orders paused"),
        (tomorrow, time(7), time(8), 0, "Late start"),
    ]
    assert not [s for s in available_slots(now=at(14, 7)) if s.start.date() == TODAY]


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["customer", "employee"])
def test_only_admins_can_pause_and_nothing_changes_otherwise(shop, request, who):
    later = SlotOverride.objects.create(date=TODAY, start_time=time(15), end_time=time(16), max_orders=1, reason="x")

    with pytest.raises(PermissionDenied):
        pause_online_orders_today(request.getfixturevalue(who), now=at(14, 7))

    assert list(SlotOverride.objects.all()) == [later]


@pytest.mark.django_db
def test_pause_refuses_when_nothing_is_left_today(shop, admin_user):
    with pytest.raises(ValidationError, match="already closed"):
        pause_online_orders_today(admin_user, now=at(16, 0))  # the last slot (15:45) has ended
    StoreHours.objects.filter(day_of_week=TODAY.weekday()).delete()
    with pytest.raises(ValidationError, match="already closed"):
        pause_online_orders_today(admin_user, now=at(9, 0))  # no hours today at all
    assert not SlotOverride.objects.exists()


@pytest.mark.django_db
def test_pause_before_opening_closes_the_whole_day(shop, admin_user):
    override = pause_online_orders_today(admin_user, now=at(9, 3))
    assert (override.start_time, override.end_time) == (time(14), time(16))
