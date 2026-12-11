from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from accounts.tests.factories import EmployeeFactory, RewardsAccountFactory
from orders.models import Order
from orders.queries import STAFF_SORTS, staff_orders
from orders.tests.factories import CartFactory, OrderFactory

pytestmark = pytest.mark.django_db

S, T = Order.Status, Order.Type
DAY = datetime(2026, 12, 10).date()


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def walk_in(rung_up_at, **kwargs):
    order = OrderFactory(order_type=T.IN_STORE, pickup_time=None, **kwargs)
    Order.all_objects.filter(pk=order.pk).update(created_at=rung_up_at)
    return order


def pks(orders):
    return {o.pk for o in orders}


def test_staff_orders_filters_by_status_type_day_and_find():
    tomorrow = DAY + timedelta(days=1)
    maya = OrderFactory(
        status=S.PICKED_UP,
        customer_name="Maya Lopez",
        pickup_time=at(DAY, 9),
        rewards_account=RewardsAccountFactory(phone="8065551234"),
    )
    sam = OrderFactory(status=S.CANCELLED, customer_name="Sam Lee", pickup_time=at(DAY, 23, 45))
    # Placed late yesterday for a pickup tomorrow: it belongs to tomorrow.
    jordan = OrderFactory(status=S.PLACED, customer_name="Jordan Kim", pickup_time=at(tomorrow, 7))
    Order.all_objects.filter(pk=jordan.pk).update(created_at=at(DAY - timedelta(days=1), 22))
    alex = walk_in(at(DAY, 0, 5), status=S.PREPARING, customer_name="Alex")

    assert pks(staff_orders()) == pks([maya, sam, jordan, alex])
    assert pks(staff_orders(status=S.CANCELLED)) == {sam.pk}
    assert pks(staff_orders(order_type=T.IN_STORE)) == {alex.pk}
    assert pks(staff_orders(order_type=T.ONLINE)) == pks([maya, sam, jordan])
    assert pks(staff_orders(day=DAY)) == pks([maya, sam, alex])
    assert pks(staff_orders(day=tomorrow)) == {jordan.pk}
    assert pks(staff_orders(find="maya")) == {maya.pk}  # name
    assert pks(staff_orders(find="(806) 555-1234")) == {maya.pk}  # phone, however it's typed
    assert pks(staff_orders(find=f"#{sam.pk}")) == {sam.pk}  # order number
    assert pks(staff_orders(day=DAY, order_type=T.ONLINE, status=S.PICKED_UP)) == {maya.pk}
    assert pks(staff_orders(day=DAY, find="jordan")) == set()
    # Unknown filter values are ignored rather than emptying the list.
    assert pks(staff_orders(status="nonsense", order_type="drone")) == pks([maya, sam, jordan, alex])


def test_staff_orders_sorts_only_by_whitelisted_values():
    # Created in this order, so pk/created_at order is a, b, c.
    a = OrderFactory(customer_name="Cara", pickup_time=at(DAY, 11), total=Decimal("4.50"))
    b = OrderFactory(customer_name="ann", pickup_time=at(DAY, 9), total=Decimal("12.00"))
    c = walk_in(at(DAY, 10), customer_name="Ben", total=Decimal("7.25"))
    Order.all_objects.filter(pk=a.pk).update(created_at=at(DAY, 8))
    Order.all_objects.filter(pk=b.pk).update(created_at=at(DAY, 8, 30))

    def order_of(sort):
        return [o.pk for o in staff_orders(sort=sort)]

    newest = [c.pk, b.pk, a.pk]
    assert order_of("newest") == newest
    assert order_of("oldest") == [a.pk, b.pk, c.pk]
    assert order_of("due") == [b.pk, c.pk, a.pk]  # pickup time, or ring-up time for walk-ins
    assert order_of("-total") == [b.pk, c.pk, a.pk]
    assert order_of("total") == [a.pk, c.pk, b.pk]
    assert order_of("name") == [b.pk, c.pk, a.pk]  # case-insensitive
    # Anything not on the whitelist, including raw field names, falls back to newest.
    for sneaky in ("", "bogus", "pk", "-pk", "placed_by__password", "total; DROP TABLE orders_order"):
        assert order_of(sneaky) == newest


def test_staff_orders_never_include_carts_or_pos_drafts():
    placed = OrderFactory(customer_name="Maya")
    CartFactory(customer_name="Maya cart")
    CartFactory(customer_name="Maya draft", order_type=T.IN_STORE, placed_by=EmployeeFactory())

    assert pks(staff_orders()) == {placed.pk}
    assert pks(staff_orders(status=S.CART)) == {placed.pk}  # "cart" isn't a filter; it's ignored
    assert pks(staff_orders(find="maya", order_type=T.IN_STORE)) == set()
    for sort in STAFF_SORTS:
        assert pks(staff_orders(sort=sort)) == {placed.pk}
