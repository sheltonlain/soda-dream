from decimal import Decimal

import pytest

from menu.forms import MenuItemForm
from menu.models import MenuItemSize, Size
from menu.tests.factories import MenuCategoryFactory, MenuItemFactory, MenuItemSizeFactory, SizeFactory
from orders.tests.factories import OrderItemFactory

pytestmark = pytest.mark.django_db


def item_data(category, **fields):
    """POST data for MenuItemForm. Leave out has_sizes for a treat (an unchecked box sends nothing)."""
    return {"name": "Cherry Fizz", "category": category.pk, "display_order": "0", "is_active": "on", **fields}


def price_key(size):
    return MenuItemForm.price_field_name(size)


def test_a_drink_needs_a_price_for_every_size_and_a_treat_needs_one_price():
    small, large = SizeFactory(name="Small"), SizeFactory(name="Large")
    treats = MenuCategoryFactory(name="Treats")

    drink_missing = MenuItemForm(item_data(treats, has_sizes="on", **{price_key(small): "3.00"}))
    treat_missing = MenuItemForm(item_data(treats, name="Sugar Cookie"))
    drink = MenuItemForm(item_data(treats, has_sizes="on", **{price_key(small): "3.00", price_key(large): "4.00"}))
    treat = MenuItemForm(item_data(treats, name="Sugar Cookie", price="2.00"))

    assert drink_missing.errors.get(price_key(large)) == ["Enter a price for Large."]
    assert treat_missing.errors.get("price") == ["Enter a price."]
    assert drink.is_valid(), drink.errors
    assert treat.is_valid(), treat.errors
    fizz, cookie = drink.save(), treat.save()
    assert {(r.size.name, r.price) for r in fizz.item_sizes.all()} == {
        ("Small", Decimal("3.00")),
        ("Large", Decimal("4.00")),
    }
    assert [(r.size, r.price) for r in cookie.item_sizes.all()] == [(Size.objects.one_size(), Decimal("2.00"))]


def test_an_ordered_item_cannot_switch_between_sizes_and_one_price():
    small = SizeFactory(name="Small")
    drinks = MenuCategoryFactory(name="Drinks")
    fizz = MenuItemFactory(name="Cherry Fizz", category=drinks)
    OrderItemFactory(item_size=MenuItemSizeFactory(item=fizz, size=small))
    cookie = MenuItemFactory(name="Sugar Cookie", category=drinks, has_sizes=False)
    OrderItemFactory(item_size=MenuItemSizeFactory(item=cookie, size=Size.objects.one_size()))

    to_one_price = MenuItemForm(item_data(drinks, price="3.00"), instance=fizz)
    to_sizes = MenuItemForm(
        item_data(drinks, name="Sugar Cookie", has_sizes="on", **{price_key(small): "2.00"}), instance=cookie
    )

    assert to_one_price.errors.get("has_sizes") == [
        "Cherry Fizz has already been ordered with sizes, so that can't change. Archive it and add a new item instead."
    ]
    assert to_sizes.errors.get("has_sizes") == [
        "Sugar Cookie has already been ordered with one price, so that can't change. "
        "Archive it and add a new item instead."
    ]
    assert MenuItemSize.objects.count() == 2
