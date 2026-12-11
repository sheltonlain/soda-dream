from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.models import PointsTransaction
from accounts.tests.factories import EmployeeFactory, VerifiedCustomerFactory
from menu.tests.factories import RewardItemFactory, make_item
from orders.models import Order
from orders.services import cancel_order, complete_card_payment
from orders.tests.factories import CartFactory, OrderFactory, OrderItemFactory
from orders.tests.test_slots import at
from payments import gateway
from payments.models import GiftCardTransaction, Payment
from payments.tests.factories import GiftCardFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def placed(shop, fake_gateway):
    """A placed online order paid every way at once: a 50-point reward drink, a $3.00 drink, $3.25 total,
    $2.00 from a gift card and $1.25 on a card. The customer has 10 points left and the gift card is used up.
    """
    user = VerifiedCustomerFactory()
    account = user.rewards_account
    account.add_points(60, PointsTransaction.Kind.ADJUST)
    drink = make_item(prices=["3.00"])
    reward = RewardItemFactory(name="Free Drink", categories=[drink.category], points_cost=50)
    gift_card = GiftCardFactory(balance=Decimal("2.00"), owner=account)
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30))
    cart.set_gift_card(gift_card, account)
    item_size = drink.item_sizes.get()
    OrderItemFactory(order=cart, item_size=item_size).apply_reward(reward, account, user)
    OrderItemFactory(order=cart, item_size=item_size)
    charge = fake_gateway.charge(125, cart.pk)
    order = complete_card_payment(cart.pk, charge.processor_id)
    assert order.total == Decimal("3.25")
    return order


def test_cancelling_refunds_the_card_points_and_gift_card_so_payments_sum_to_zero(placed, fake_gateway):
    employee = EmployeeFactory()
    account = placed.rewards_account
    gift_card = placed.payments.get(method=Payment.Method.GIFT_CARD).gift_card
    card_payment = placed.payments.get(method=Payment.Method.STRIPE_CARD)

    cancel_order(placed.pk, by=employee, reason="Customer called to cancel")

    order = Order.objects.get(pk=placed.pk)
    assert order.status == Order.Status.CANCELLED
    change = order.status_changes.last()
    assert (change.to_status, change.changed_by, change.reason) == (
        Order.Status.CANCELLED,
        employee,
        "Customer called to cancel",
    )

    # The card is refunded through the processor, and every payment has a matching negative row.
    assert fake_gateway.refunds == [(card_payment.processor_id, 125)]
    assert sum(p.amount for p in order.payments.all()) == Decimal("0.00")
    assert sorted(order.payments.filter(amount__lt=0).values_list("method", "amount")) == [
        (Payment.Method.GIFT_CARD, Decimal("-2.00")),
        (Payment.Method.STRIPE_CARD, Decimal("-1.25")),
    ]

    # The 50 points spent come back, with a ledger row.
    account.refresh_from_db()
    assert account.points_balance == 60
    refund_row = account.points_transactions.filter(order=order, kind=PointsTransaction.Kind.ADJUST).get()
    assert (refund_row.points, refund_row.created_by) == (50, employee)

    # The used-up gift card gets its $2.00 back and is active again, with a ledger row.
    gift_card.refresh_from_db()
    assert (gift_card.balance, gift_card.is_active) == (Decimal("2.00"), True)
    refund_txn = gift_card.transactions.get(kind=GiftCardTransaction.Kind.REFUND)
    assert (refund_txn.amount, refund_txn.balance_before, refund_txn.balance_after) == (
        Decimal("2.00"),
        Decimal("0.00"),
        Decimal("2.00"),
    )


def test_retrying_a_cancel_after_a_database_failure_reuses_the_card_refund(placed, fake_gateway, monkeypatch):
    """The card refund went through but a later step failed and rolled back: the retry must not get stuck on
    'already refunded' and must not refund twice."""
    employee = EmployeeFactory()
    card_payment = placed.payments.get(method=Payment.Method.STRIPE_CARD)
    real_change_status = Order.change_status

    def fail_once(self, *args, **kwargs):
        monkeypatch.setattr(Order, "change_status", real_change_status)
        raise RuntimeError("database hiccup")

    monkeypatch.setattr(Order, "change_status", fail_once)
    with pytest.raises(RuntimeError):
        cancel_order(placed.pk, by=employee, reason="Out of ice")
    assert Order.objects.get(pk=placed.pk).status == Order.Status.PLACED  # rolled back

    cancel_order(placed.pk, by=employee, reason="Out of ice")

    assert Order.objects.get(pk=placed.pk).status == Order.Status.CANCELLED
    assert fake_gateway.refunds == [(card_payment.processor_id, 125)]  # one real refund
    assert sum(p.amount for p in placed.payments.all()) == Decimal("0.00")


def test_a_refused_card_refund_stops_the_cancel_with_nothing_changed(placed, fake_gateway):
    account = placed.rewards_account
    gift_card = placed.payments.get(method=Payment.Method.GIFT_CARD).gift_card
    payments_before = list(placed.payments.values_list("method", "amount"))
    points_rows_before = account.points_transactions.count()
    fake_gateway.refund_status = gateway.FAILED

    with pytest.raises(ValidationError, match="wasn't cancelled"):
        cancel_order(placed.pk, by=EmployeeFactory(), reason="Customer changed their mind")

    order = Order.objects.get(pk=placed.pk)
    assert order.status == Order.Status.PLACED
    assert not order.status_changes.filter(to_status=Order.Status.CANCELLED).exists()
    assert list(order.payments.values_list("method", "amount")) == payments_before
    account.refresh_from_db()
    assert (account.points_balance, account.points_transactions.count()) == (10, points_rows_before)
    gift_card.refresh_from_db()
    assert (gift_card.balance, gift_card.is_active) == (Decimal("0.00"), False)
    assert not gift_card.transactions.filter(kind=GiftCardTransaction.Kind.REFUND).exists()
    assert fake_gateway.refunds == []


def test_a_cancel_needs_staff_and_a_reason_and_otherwise_changes_nothing(placed, fake_gateway):
    owner = placed.placed_by

    with pytest.raises(PermissionDenied):
        cancel_order(placed.pk, by=owner, reason="Changed my mind")  # customers can't cancel, even their own
    with pytest.raises(PermissionDenied):
        placed.change_status(Order.Status.CANCELLED, by=owner, reason="Changed my mind")  # nor around the service
    for blank in ("", "   "):
        with pytest.raises(ValidationError, match="reason"):
            cancel_order(placed.pk, by=EmployeeFactory(), reason=blank)

    order = Order.objects.get(pk=placed.pk)
    assert order.status == Order.Status.PLACED
    assert not order.payments.filter(amount__lt=0).exists()
    assert fake_gateway.refunds == []
    placed.rewards_account.refresh_from_db()
    assert placed.rewards_account.points_balance == 10


def test_a_pending_card_refund_still_cancels_the_order(placed, fake_gateway):
    fake_gateway.refund_status = gateway.PENDING

    cancel_order(placed.pk, by=EmployeeFactory(), reason="Closing early")

    order = Order.objects.get(pk=placed.pk)
    assert order.status == Order.Status.CANCELLED
    assert sum(p.amount for p in order.payments.all()) == Decimal("0.00")


def test_a_cancelled_order_can_t_be_cancelled_or_advanced_again(placed, fake_gateway):
    employee = EmployeeFactory()
    cancel_order(placed.pk, by=employee, reason="Duplicate order")

    with pytest.raises(ValidationError, match="can't be cancelled"):
        cancel_order(placed.pk, by=employee, reason="Again")
    order = Order.objects.get(pk=placed.pk)
    assert order.next_status is None and not order.can_cancel
    with pytest.raises(ValidationError):
        order.advance(by=employee)
    assert len(fake_gateway.refunds) == 1
    assert order.payments.filter(amount__lt=0).count() == 2  # no second set of refund rows


@pytest.mark.parametrize("status", [Order.Status.PREPARING, Order.Status.READY])
def test_any_active_order_can_be_cancelled_but_finished_ones_can_t(status):
    employee = EmployeeFactory()
    order = OrderFactory(status=status)

    cancel_order(order.pk, by=employee, reason="Spilled")

    assert Order.objects.get(pk=order.pk).status == Order.Status.CANCELLED
    with pytest.raises(ValidationError, match="can't be cancelled"):
        cancel_order(OrderFactory(status=Order.Status.PICKED_UP).pk, by=employee, reason="Too late")
    with pytest.raises(Order.DoesNotExist):
        cancel_order(CartFactory().pk, by=employee, reason="Not an order")  # carts are never cancelled


def test_cancelling_an_in_store_order_says_what_cash_or_terminal_money_to_hand_back():
    employee = EmployeeFactory()
    cash = OrderFactory(status=Order.Status.PREPARING, order_type=Order.Type.IN_STORE, total=Decimal("4.33"))
    Payment.objects.create(order=cash, method=Payment.Method.CASH, amount=Decimal("4.33"))
    terminal = OrderFactory(status=Order.Status.PREPARING, order_type=Order.Type.IN_STORE, total=Decimal("6.50"))
    gift_card = GiftCardFactory(balance=Decimal("2.00"))
    gift_payment = Payment.objects.create(
        order=terminal, method=Payment.Method.GIFT_CARD, amount=Decimal("2.00"), gift_card=gift_card
    )
    gift_card.redeem(Decimal("2.00"), gift_payment)
    Payment.objects.create(order=terminal, method=Payment.Method.STORE_CARD, amount=Decimal("4.50"), card_last4="1111")

    assert cash.money_to_hand_back() == []  # nothing until it's cancelled
    cancel_order(cash.pk, by=employee, reason="Wrong drink")
    cancel_order(terminal.pk, by=employee, reason="Wrong drink")

    assert cash.money_to_hand_back() == [("Cash", Decimal("4.33"))]
    assert terminal.money_to_hand_back() == [
        ("Card (store terminal) ••••1111", Decimal("4.50"))
    ]  # gift card is automatic
    gift_card.refresh_from_db()
    assert gift_card.balance == Decimal("2.00")
