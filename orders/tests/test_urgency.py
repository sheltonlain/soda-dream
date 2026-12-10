from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.tests.factories import EmployeeFactory
from orders.models import Order, OrderStatusChange
from orders.tests.factories import OrderFactory

pytestmark = pytest.mark.django_db

NOW = timezone.now().replace(microsecond=0)
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)


def walk_in(rung_up_at, status=Order.Status.PREPARING):
    """An in-store order rung up (sent to Preparing) at `rung_up_at`."""
    order = OrderFactory(status=Order.Status.CART, order_type=Order.Type.IN_STORE, pickup_time=None)
    order.change_status(Order.Status.PREPARING, by=EmployeeFactory())
    OrderStatusChange.objects.filter(order=order).update(changed_at=rung_up_at)
    order.status = status
    return order


def urgency(order, now=NOW):
    u = order.urgency(now)
    return (u.level, u.label)


def test_online_orders_turn_amber_within_10_minutes_of_pickup_and_red_once_late():
    def online(pickup_in):
        return OrderFactory(status=Order.Status.PLACED, pickup_time=NOW + pickup_in)

    assert urgency(online(25 * MIN)) == ("normal", "due in 25 min")
    assert urgency(online(10 * MIN + SEC)) == ("normal", "due in 11 min")
    assert urgency(online(10 * MIN)) == ("amber", "due in 10 min")
    assert urgency(online(3 * MIN)) == ("amber", "due in 3 min")
    assert urgency(online(0 * MIN)) == ("amber", "due now")
    assert urgency(online(-SEC)) == ("red", "1 min late")
    assert urgency(online(-7 * MIN)) == ("red", "7 min late")


def test_walk_ins_turn_amber_after_5_minutes_waiting_and_red_after_10():
    assert urgency(walk_in(NOW - 2 * MIN)) == ("normal", "waiting 2 min")
    assert urgency(walk_in(NOW - 5 * MIN)) == ("normal", "waiting 5 min")
    assert urgency(walk_in(NOW - 5 * MIN - SEC)) == ("amber", "waiting 5 min")
    assert urgency(walk_in(NOW - 10 * MIN)) == ("amber", "waiting 10 min")
    assert urgency(walk_in(NOW - 10 * MIN - SEC)) == ("red", "waiting 10 min")


def test_ready_orders_turn_red_after_10_minutes_in_ready_whatever_their_type():
    def ready(order_type, ready_for):
        order = OrderFactory(status=Order.Status.READY, order_type=order_type, pickup_time=NOW + 30 * MIN)
        OrderStatusChange.objects.create(
            order=order, from_status="preparing", to_status="ready", changed_by=EmployeeFactory()
        )
        order.status_changes.update(changed_at=NOW - ready_for)
        return order

    for order_type in Order.Type.values:
        assert urgency(ready(order_type, 4 * MIN)) == ("normal", "waiting 4 min")
        assert urgency(ready(order_type, 10 * MIN)) == ("normal", "waiting 10 min")
        assert urgency(ready(order_type, 10 * MIN + SEC)) == ("red", "waiting 10 min")
