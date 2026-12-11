from decimal import Decimal

import pytest

from accounts.tests.factories import EmployeeFactory, VerifiedCustomerFactory
from menu.tests.factories import make_item
from orders.models import Order
from orders.services import PlacementError, complete_card_payment
from orders.tests.factories import CartFactory, OrderFactory, OrderItemFactory
from orders.tests.test_slots import at
from payments.models import GiftCardTransaction, Payment
from payments.tests.factories import GiftCardFactory


@pytest.fixture
def cart(shop):
    """Two $3.00 drinks ($6.50 with tax), 14:30 pickup, a $2.00 gift card chosen: $4.50 is due on the card."""
    user = VerifiedCustomerFactory()
    card = GiftCardFactory(balance=Decimal("2.00"), owner=user.rewards_account)
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30), gift_card=card)
    OrderItemFactory(order=cart, item_size=make_item(prices=["3.00"]).item_sizes.get(), quantity=2)
    return cart


def test_gift_card_plus_card_places_the_order_once_with_two_payments(cart, fake_gateway):
    charge = fake_gateway.charge(450, cart.pk)  # confirmed in the browser

    first = complete_card_payment(cart.pk, charge.processor_id)
    second = complete_card_payment(cart.pk, charge.processor_id)  # reload of the return page

    assert first.pk == second.pk == cart.pk
    order = Order.all_objects.get(pk=cart.pk)
    assert order.status == Order.Status.PLACED
    payments = list(Payment.objects.filter(order=order).values_list("method", "amount", "processor_id", "card_last4"))
    assert payments == [
        (Payment.Method.GIFT_CARD, Decimal("2.00"), "", ""),
        (Payment.Method.STRIPE_CARD, Decimal("4.50"), charge.processor_id, "4242"),
    ]
    assert sum(amount for _, amount, _, _ in payments) == order.total == Decimal("6.50")
    assert cart.gift_card.transactions.filter(kind=GiftCardTransaction.Kind.REDEEM).count() == 1
    assert fake_gateway.refunds == []


def _sell_out_the_item(cart):
    cart.items.get().item_size.item.set_sold_out(True, EmployeeFactory())


def _fill_the_slot(cart):
    OrderFactory.create_batch(2, pickup_time=cart.pickup_time)  # 2 per slot in the shop fixture


@pytest.mark.parametrize(
    ("change", "message"),
    [(_sell_out_the_item, "sold out"), (_fill_the_slot, "pickup time")],
    ids=["item-sold-out", "slot-filled"],
)
def test_a_failed_recheck_after_the_charge_refunds_the_card_and_places_nothing(cart, fake_gateway, change, message):
    charge = fake_gateway.charge(450, cart.pk)
    change(cart)  # happened while the customer was typing their card number

    with pytest.raises(PlacementError, match=message) as excinfo:
        complete_card_payment(cart.pk, charge.processor_id)

    assert "refunded" in str(excinfo.value)
    assert fake_gateway.refunds == [(charge.processor_id, 450)]
    order = Order.all_objects.get(pk=cart.pk)
    assert order.status == Order.Status.CART
    assert not Payment.objects.filter(order=order).exists()
    card = cart.gift_card
    card.refresh_from_db()
    assert card.balance == Decimal("2.00")
    assert list(card.transactions.values_list("kind", flat=True)) == [GiftCardTransaction.Kind.ISSUE]


@pytest.mark.parametrize(
    ("charge_kwargs", "refunded"),
    [
        ({"status": "requires_payment_method"}, False),  # declined: nothing was taken
        ({"order_id": "other"}, False),  # paid for a different cart: not this order's money
        ({"amount_cents": 300}, True),  # cart changed after Pay: $3.00 charged, $4.50 due
    ],
    ids=["declined", "different-cart", "amount-mismatch"],
)
def test_a_bad_card_payment_is_rejected_and_changes_nothing(cart, fake_gateway, charge_kwargs, refunded):
    amount_cents = charge_kwargs.get("amount_cents", 450)
    order_id = CartFactory().pk if charge_kwargs.get("order_id") == "other" else cart.pk
    charge = fake_gateway.charge(amount_cents, order_id, status=charge_kwargs.get("status", "succeeded"))

    with pytest.raises(PlacementError):
        complete_card_payment(cart.pk, charge.processor_id)

    assert fake_gateway.refunds == ([(charge.processor_id, amount_cents)] if refunded else [])
    order = Order.all_objects.get(pk=cart.pk)
    assert order.status == Order.Status.CART
    assert not Payment.objects.exists()
    card = cart.gift_card
    card.refresh_from_db()
    assert card.balance == Decimal("2.00")


def test_a_refund_that_fails_tells_the_customer_to_ask_staff(cart, fake_gateway):
    charge = fake_gateway.charge(450, cart.pk)
    _sell_out_the_item(cart)
    fake_gateway.refund_status = "failed"

    with pytest.raises(PlacementError, match="ask staff"):
        complete_card_payment(cart.pk, charge.processor_id)

    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART


def test_a_pending_refund_counts_as_refunded(cart, fake_gateway):
    charge = fake_gateway.charge(450, cart.pk)
    _sell_out_the_item(cart)
    fake_gateway.refund_status = "pending"

    with pytest.raises(PlacementError, match=r"refunded \$4.50"):
        complete_card_payment(cart.pk, charge.processor_id)


def test_paying_again_for_an_order_placed_another_way_refunds_the_new_charge(cart, fake_gateway):
    first = fake_gateway.charge(450, cart.pk)
    complete_card_payment(cart.pk, first.processor_id)
    second = fake_gateway.charge(450, cart.pk)  # a second tab paid for the same cart

    with pytest.raises(PlacementError, match="already placed"):
        complete_card_payment(cart.pk, second.processor_id)

    assert fake_gateway.refunds == [(second.processor_id, 450)]
    assert Payment.objects.filter(method=Payment.Method.STRIPE_CARD).count() == 1


def test_a_payment_that_cant_be_read_says_so_instead_of_blaming_the_order(cart, fake_gateway):
    with pytest.raises(PlacementError, match="couldn't confirm your card payment"):
        complete_card_payment(cart.pk, "pi_unreadable")  # the processor can't be reached right now

    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART
