from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from menu.tests.factories import AddInCategoryFactory, AddInFactory, make_item
from orders.models import Order
from orders.tests.factories import CartFactory, OrderItemAddInFactory, OrderItemFactory


@pytest.mark.django_db
def test_a_user_has_at_most_one_cart(customer):
    cart = Order.cart_for(customer)

    assert Order.cart_for(customer) == cart
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.all_objects.create(placed_by=customer, status=Order.Status.CART)


@pytest.mark.django_db
def test_line_total_is_size_price_times_quantity_and_subtotal_adds_lines():
    small, large = make_item(prices=["3.25", "4.65"]).item_sizes.all()
    cart = CartFactory()
    two_small = OrderItemFactory(order=cart, item_size=small, quantity=2)
    OrderItemFactory(order=cart, item_size=large, quantity=1)

    assert two_small.line_total() == Decimal("6.50")
    assert cart.calculate_subtotal() == Decimal("11.15")


@pytest.mark.django_db
def test_line_price_adds_add_ins_times_their_quantity_then_times_line_quantity():
    medium = make_item(prices=["4.00"]).item_sizes.get()
    cart = CartFactory()
    line = OrderItemFactory(order=cart, item_size=medium, quantity=2)
    OrderItemAddInFactory(order_item=line, add_in=AddInFactory(name="Vanilla", price="0.50"), quantity=2)
    OrderItemAddInFactory(order_item=line, add_in=AddInFactory(name="Coconut Cream", price="0.75"), quantity=1)
    OrderItemFactory(order=cart, item_size=medium, quantity=1)  # plain line, no add-ins

    assert line.price_each() == Decimal("5.75")  # 4.00 + 2 × 0.50 + 0.75
    assert line.line_total() == Decimal("11.50")
    assert cart.calculate_subtotal() == Decimal("15.50")


def _sold_out(item_size):
    item_size.item.is_sold_out = True
    item_size.item.save()


def _archived(item_size):
    item_size.item.is_active = False
    item_size.item.save()


def _category_hidden(item_size):
    item_size.item.category.is_active = False
    item_size.item.category.save()


def _size_retired(item_size):
    item_size.size.is_active = False
    item_size.size.save()


@pytest.mark.django_db
@pytest.mark.parametrize("make_unorderable", [_sold_out, _archived, _category_hidden, _size_retired])
def test_add_item_rejects_unorderable_items(customer, make_unorderable):
    item_size = make_item().item_sizes.get()
    make_unorderable(item_size)
    cart = Order.cart_for(customer)

    with pytest.raises(ValidationError):
        cart.add_item(item_size, quantity=1)
    assert not cart.items.exists()


@pytest.mark.django_db
def test_add_item_accepts_an_orderable_item(customer):
    item_size = make_item().item_sizes.get()
    cart = Order.cart_for(customer)

    line = cart.add_item(item_size, quantity=2)

    assert list(cart.items.all()) == [line]
    assert line.quantity == 2


@pytest.mark.django_db
def test_staff_manager_hides_carts(customer):
    cart = Order.cart_for(customer)
    placed = CartFactory(status=Order.Status.PLACED, placed_by=customer)

    assert list(Order.objects.all()) == [placed]
    assert set(Order.all_objects.all()) == {cart, placed}


@pytest.mark.django_db
@pytest.mark.parametrize("quantity", [0, 21])
def test_quantity_must_be_between_1_and_20(quantity):
    line = OrderItemFactory()

    with pytest.raises(ValidationError):
        line.set_quantity(quantity)
    with pytest.raises(ValidationError):
        line.order.add_item(line.item_size, quantity)


@pytest.mark.django_db
def test_sold_out_line_can_go_down_but_not_up():
    line = OrderItemFactory(quantity=3)
    _sold_out(line.item_size)

    line.set_quantity(2)
    assert line.quantity == 2
    with pytest.raises(ValidationError):
        line.set_quantity(3)
    line.refresh_from_db()
    assert line.quantity == 2


@pytest.mark.django_db
def test_change_switches_size_of_the_same_item_only():
    small, large = make_item(prices=["3.00", "4.00"]).item_sizes.all()
    line = OrderItemFactory(item_size=small)

    line.change(large, 2)
    line.refresh_from_db()
    assert (line.item_size, line.line_total()) == (large, Decimal("8.00"))

    other = make_item().item_sizes.get()
    with pytest.raises(ValidationError):
        line.change(other, 1)


@pytest.mark.django_db
def test_placed_order_lines_cannot_be_changed():
    line = OrderItemFactory(order=CartFactory(status=Order.Status.PLACED))

    with pytest.raises(ValidationError):
        line.set_quantity(2)
    with pytest.raises(ValidationError):
        line.order.add_item(line.item_size)


@pytest.mark.django_db
def test_snapshotted_unit_price_wins_over_current_price():
    line = OrderItemFactory(quantity=2, unit_price=Decimal("2.50"))
    line.item_size.price = Decimal("9.99")
    line.item_size.save()

    assert line.line_total() == Decimal("5.00")


@pytest.fixture
def byo_line(customer):
    """A Build Your Own cart line: Cola base + 2× Vanilla."""
    bases = AddInCategoryFactory(name="Bases", min_choices=1, max_choices=1)
    flavors = AddInCategoryFactory(name="Flavors")
    item = make_item(name="Build Your Own Soda")
    item.allowed_add_in_categories.set([bases, flavors])
    picks = {
        "cola": AddInFactory(category=bases, name="Cola"),
        "vanilla": AddInFactory(category=flavors, name="Vanilla"),
    }
    picks["root_beer"] = AddInFactory(category=bases, name="Root Beer")
    line = Order.cart_for(customer).add_item(item.item_sizes.get(), 1, {picks["cola"]: 1, picks["vanilla"]: 2})
    return line, picks


@pytest.mark.django_db
def test_editing_a_line_rechecks_add_ins_and_keeps_the_old_ones_on_error(byo_line):
    line, picks = byo_line
    before = line.add_in_quantities()

    with pytest.raises(ValidationError):  # two bases
        line.change(line.item_size, 1, {picks["cola"]: 1, picks["root_beer"]: 1})

    picks["vanilla"].is_sold_out = True
    picks["vanilla"].save()
    with pytest.raises(ValidationError):  # still asks for the now sold-out flavor
        line.change(line.item_size, 1, {picks["cola"]: 1, picks["vanilla"]: 2})

    line.refresh_from_db()
    assert line.add_in_quantities() == before

    line.change(line.item_size, 1, {picks["root_beer"]: 1})  # valid: swap the base, drop the flavor
    assert line.add_in_quantities() == {picks["root_beer"]: 1}
