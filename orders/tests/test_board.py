import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.tests.factories import EmployeeFactory, RewardsAccountFactory, VerifiedCustomerFactory
from orders.models import Order
from orders.queries import board_orders
from orders.tests.factories import CartFactory, OrderFactory

pytestmark = pytest.mark.django_db


def test_advance_moves_one_step_forward_and_records_who_and_when():
    employee = EmployeeFactory()
    order = OrderFactory(status=Order.Status.PLACED)

    statuses = []
    for _ in range(3):
        order.advance(by=employee)
        statuses.append(Order.objects.get(pk=order.pk).status)

    assert statuses == [Order.Status.PREPARING, Order.Status.READY, Order.Status.PICKED_UP]
    changes = order.status_changes.all()
    assert [(c.from_status, c.to_status, c.changed_by) for c in changes] == [
        (Order.Status.PLACED, Order.Status.PREPARING, employee),
        (Order.Status.PREPARING, Order.Status.READY, employee),
        (Order.Status.READY, Order.Status.PICKED_UP, employee),
    ]
    assert all(c.changed_at is not None for c in changes)

    with pytest.raises(ValidationError):
        order.advance(by=employee)  # picked up is the end
    with pytest.raises(ValidationError):
        OrderFactory(status=Order.Status.CANCELLED).advance(by=employee)


def test_customers_cant_advance_an_order():
    order = OrderFactory(status=Order.Status.PLACED)

    with pytest.raises(PermissionDenied):
        order.advance(by=VerifiedCustomerFactory())
    with pytest.raises(PermissionDenied):
        order.advance(by=order.placed_by)

    assert Order.objects.get(pk=order.pk).status == Order.Status.PLACED
    assert not order.status_changes.exists()


def test_board_shows_active_orders_and_find_matches_name_phone_or_order_number():
    S = Order.Status
    maya = OrderFactory(status=S.PLACED, customer_name="Maya Lopez", rewards_account=RewardsAccountFactory())
    preparing = OrderFactory(status=S.PREPARING, customer_name="Sam Lee")
    ready = OrderFactory(status=S.READY, customer_name="Jordan Kim")
    walk_in = OrderFactory(
        status=S.PREPARING, customer_name="Alex", rewards_account=RewardsAccountFactory(phone="8065551234")
    )
    for gone in (S.PICKED_UP, S.CANCELLED):
        OrderFactory(status=gone, customer_name="Maya Gone")
    CartFactory(customer_name="Maya Cart")

    def found(find=""):
        return set(board_orders(find=find))

    assert found() == {maya, preparing, ready, walk_in}
    assert found("maya") == {maya}  # name, case ignored; carts and finished orders never match
    assert found("555-1234") == {walk_in}  # phone, however it's typed
    assert found("(806) 555-12") == {walk_in}
    assert found(f"#{ready.pk}") == {ready}  # order number, with or without #
    assert found(str(ready.pk)) >= {ready}
    assert found("nobody") == set()
