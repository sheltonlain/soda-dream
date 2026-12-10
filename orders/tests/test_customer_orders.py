import pytest

from accounts.tests.factories import (
    AdminFactory,
    EmployeeFactory,
    RewardsAccountFactory,
    UserFactory,
    VerifiedCustomerFactory,
)
from orders.models import Order
from orders.queries import customer_orders
from orders.tests.factories import CartFactory, OrderFactory

pytestmark = pytest.mark.django_db


def test_visible_to_shows_staff_everything_and_customers_only_their_rewards_account():
    maya = VerifiedCustomerFactory()
    sam = VerifiedCustomerFactory()
    employee = EmployeeFactory()
    online = OrderFactory(placed_by=maya, rewards_account=maya.rewards_account)
    in_store = OrderFactory(  # rung up by an employee, linked to Maya's rewards account by phone
        placed_by=employee, order_type=Order.Type.IN_STORE, rewards_account=maya.rewards_account
    )
    sams = OrderFactory(placed_by=sam, rewards_account=sam.rewards_account)
    walk_in = OrderFactory(placed_by=employee, rewards_account=RewardsAccountFactory())
    anonymous = OrderFactory(placed_by=employee, rewards_account=None)
    CartFactory(placed_by=maya, rewards_account=maya.rewards_account)  # carts never show

    def visible(user):
        return set(Order.objects.visible_to(user))

    everything = {online, in_store, sams, walk_in, anonymous}
    assert visible(employee) == everything
    assert visible(AdminFactory()) == everything
    assert visible(maya) == {online, in_store}
    assert visible(sam) == {sams}
    assert visible(UserFactory()) == set()  # no rewards account yet (unverified)


def test_customer_orders_are_newest_first_and_filter_by_a_known_status_only():
    maya = VerifiedCustomerFactory()
    S = Order.Status
    picked_up = OrderFactory(placed_by=maya, rewards_account=maya.rewards_account, status=S.PICKED_UP)
    cancelled = OrderFactory(placed_by=maya, rewards_account=maya.rewards_account, status=S.CANCELLED)
    preparing = OrderFactory(placed_by=maya, rewards_account=maya.rewards_account, status=S.PREPARING)
    OrderFactory(rewards_account=RewardsAccountFactory(), status=S.PICKED_UP)  # someone else's

    assert list(customer_orders(maya)) == [preparing, cancelled, picked_up]
    assert list(customer_orders(maya, status="picked_up")) == [picked_up]
    assert list(customer_orders(maya, status="cancelled")) == [cancelled]
    # Unknown statuses (and "cart") are ignored rather than erroring or emptying the list.
    assert list(customer_orders(maya, status="bogus")) == [preparing, cancelled, picked_up]
    assert list(customer_orders(maya, status="cart")) == [preparing, cancelled, picked_up]
