from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.tests.factories import EmployeeFactory, VerifiedCustomerFactory
from menu.tests.factories import AddInFactory, make_item
from orders.models import Order
from orders.services import PlacementError, place_online_order
from orders.tests.factories import CartFactory, OrderFactory, OrderItemFactory
from orders.tests.test_slots import at
from payments.models import GiftCardTransaction, Payment
from payments.tests.factories import GiftCardFactory


@pytest.fixture
def ready_cart(shop):
    """A verified customer's cart, ready to place: two $3.00 drinks ($6.50 with tax), 14:30 pickup, $20 gift card."""
    user = VerifiedCustomerFactory()
    card = GiftCardFactory(balance=Decimal("20.00"), owner=user.rewards_account)
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30), gift_card=card)
    OrderItemFactory(order=cart, item_size=make_item(prices=["3.00"]).item_sizes.get(), quantity=2)
    return cart


def test_placing_the_same_cart_twice_places_one_order_and_charges_the_gift_card_once(ready_cart):
    first = place_online_order(ready_cart.pk)
    second = place_online_order(ready_cart.pk)  # reload or double-click

    assert first.pk == second.pk == ready_cart.pk
    order = Order.all_objects.get(pk=ready_cart.pk)
    assert order.status == Order.Status.PLACED
    assert order.total == Decimal("6.50")
    assert list(Payment.objects.filter(order=order).values_list("method", "amount")) == [
        (Payment.Method.GIFT_CARD, Decimal("6.50"))
    ]
    card = ready_cart.gift_card
    card.refresh_from_db()
    assert card.balance == Decimal("13.50")
    assert card.transactions.filter(kind=GiftCardTransaction.Kind.REDEEM).count() == 1
    assert order.status_changes.filter(to_status=Order.Status.PLACED).count() == 1


def _sell_out_the_item(cart):
    cart.items.get().item_size.item.set_sold_out(True, EmployeeFactory())


def _fill_the_slot(cart):
    OrderFactory.create_batch(2, pickup_time=cart.pickup_time)  # 2 per slot in the shop fixture


@pytest.mark.parametrize(
    ("change", "message"),
    [(_sell_out_the_item, "sold out"), (_fill_the_slot, "pickup time")],
    ids=["item-sold-out", "slot-filled"],
)
def test_a_failed_recheck_places_nothing_and_charges_nothing(ready_cart, change, message):
    change(ready_cart)  # happens while the customer is on the checkout page

    with pytest.raises(PlacementError, match=message):
        place_online_order(ready_cart.pk)

    order = Order.all_objects.get(pk=ready_cart.pk)
    assert order.status == Order.Status.CART
    assert order.total is None
    assert not order.status_changes.exists()
    assert not Payment.objects.filter(order=order).exists()
    card = ready_cart.gift_card
    card.refresh_from_db()
    assert card.balance == Decimal("20.00")
    assert list(card.transactions.values_list("kind", flat=True)) == [GiftCardTransaction.Kind.ISSUE]


def test_placement_snapshots_prices_and_names_so_receipts_never_change(ready_cart):
    vanilla = AddInFactory(name="Vanilla", price=Decimal("0.50"))
    line = ready_cart.items.get()
    line.item_size.item.allowed_add_in_categories.add(vanilla.category)
    line.replace_add_ins({vanilla: 2})  # $4.00 each now: 2 × $4.00 = $8.00, $8.66 with tax

    place_online_order(ready_cart.pk)
    line.item_size.price = Decimal("9.99")
    line.item_size.save()
    vanilla.price, vanilla.name = Decimal("2.00"), "Vanilla Bean"
    vanilla.save()

    order = Order.objects.get(pk=ready_cart.pk)
    line = order.items.get()
    add_in = line.add_ins.get()
    assert (line.unit_price, add_in.unit_price, add_in.display_name) == (Decimal("3.00"), Decimal("0.50"), "Vanilla")
    assert line.line_total() == Decimal("8.00")
    assert (order.subtotal, order.discount_total, order.tax, order.total) == (
        Decimal("8.00"),
        Decimal("0.00"),
        Decimal("0.66"),
        Decimal("8.66"),
    )


def test_placement_links_the_rewards_account_and_customer_name(ready_cart):
    user = ready_cart.placed_by

    order = place_online_order(ready_cart.pk)

    assert order.rewards_account == user.rewards_account
    assert order.customer_name == user.get_full_name()
    change = order.status_changes.get()
    assert (change.from_status, change.to_status, change.changed_by) == (Order.Status.CART, Order.Status.PLACED, user)


def test_a_gift_card_that_no_longer_covers_the_total_places_nothing(ready_cart):
    ready_cart.gift_card.redeem(Decimal("15.00"))  # spent at the counter: $5.00 left, total is $6.50

    with pytest.raises(PlacementError, match="no longer covers"):
        place_online_order(ready_cart.pk)

    assert Order.all_objects.get(pk=ready_cart.pk).status == Order.Status.CART
    assert not Payment.objects.exists()


def test_an_unverified_customer_cant_place_an_order(ready_cart):
    user = ready_cart.placed_by
    user.phone_verified_at = None
    user.save()

    with pytest.raises(PlacementError, match="Verify your phone"):
        place_online_order(ready_cart.pk)


def test_a_customer_can_place_only_their_own_cart(ready_cart):
    with pytest.raises(PermissionDenied):
        ready_cart.change_status(Order.Status.PLACED, by=VerifiedCustomerFactory())
    with pytest.raises(ValidationError):
        ready_cart.change_status(Order.Status.READY, by=EmployeeFactory())  # can't skip ahead
