from decimal import Decimal

import pytest

from accounts.models import PointsTransaction
from accounts.tests.factories import RewardsAccountFactory
from orders.models import Order
from orders.tests.factories import OrderFactory


def ready_order(account, subtotal="12.80", discount="0.00", tax="1.06"):
    """A Ready order with snapshotted totals, linked to `account`."""
    subtotal, discount, tax = Decimal(subtotal), Decimal(discount), Decimal(tax)
    return OrderFactory(
        status=Order.Status.READY,
        rewards_account=account,
        subtotal=subtotal,
        discount_total=discount,
        tax=tax,
        total=subtotal - discount + tax,
    )


@pytest.mark.django_db
def test_points_post_once_when_order_is_picked_up(employee):
    account = RewardsAccountFactory(points_balance=5)
    order = ready_order(account)

    order.advance(by=employee)
    order.earn_points()  # running the pickup step again must not post twice

    account.refresh_from_db()
    earned = PointsTransaction.objects.filter(order=order, kind=PointsTransaction.Kind.EARN)
    assert [t.points for t in earned] == [12]
    assert account.points_balance == 17


@pytest.mark.parametrize(
    ("subtotal", "discount", "tax", "points"),
    [
        ("12.80", "0.00", "1.06", 12),  # tax never counts, and part of a dollar earns nothing
        ("15.00", "5.25", "0.80", 9),  # a reward discount is taken off first: $9.75
        ("4.65", "4.65", "0.00", 0),  # a fully free reward order earns nothing
    ],
)
@pytest.mark.django_db
def test_points_earned_on_subtotal_minus_discounts_before_tax(employee, subtotal, discount, tax, points):
    account = RewardsAccountFactory()
    order = ready_order(account, subtotal=subtotal, discount=discount, tax=tax)

    order.advance(by=employee)

    account.refresh_from_db()
    assert account.points_balance == points


@pytest.mark.django_db
def test_order_with_no_rewards_account_earns_nothing_at_pickup(employee):
    order = ready_order(account=None)

    order.advance(by=employee)

    assert order.status == Order.Status.PICKED_UP
    assert not PointsTransaction.objects.exists()


@pytest.mark.django_db
def test_earlier_status_changes_post_no_points(employee):
    account = RewardsAccountFactory()
    order = ready_order(account)
    order.status = Order.Status.PLACED
    order.save()

    order.advance(by=employee)  # placed -> preparing
    order.advance(by=employee)  # preparing -> ready

    account.refresh_from_db()
    assert account.points_balance == 0
