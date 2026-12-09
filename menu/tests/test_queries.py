from decimal import Decimal

import pytest

from menu.queries import category_tabs, menu_items
from menu.tests.factories import MenuCategoryFactory, MenuItemFactory, MenuItemSizeFactory, SizeFactory, make_item


def names(qs):
    return [item.name for item in qs]


@pytest.mark.django_db
def test_menu_items_filters_searches_sorts_and_hides_archived():
    sodas = MenuCategoryFactory(name="Sodas", display_order=1)
    treats = MenuCategoryFactory(name="Treats", display_order=2)
    retired = MenuCategoryFactory(name="Retired", display_order=3, is_active=False)
    make_item(name="Root Beer Float", category=sodas, display_order=2, prices=["4.50"])
    make_item(name="Cherry Fizz", category=sodas, display_order=1, prices=["3.25"], description="Vanilla cream")
    make_item(name="Vanilla Cookie", category=treats, display_order=1, prices=["2.00"], is_popular=True)
    make_item(name="Old Soda", category=sodas, is_active=False)
    make_item(name="Hidden Treat", category=retired)

    # Default: popular items first, then menu order (category order, then item order);
    # archived items and inactive categories excluded.
    assert names(menu_items()) == ["Vanilla Cookie", "Cherry Fizz", "Root Beer Float"]
    # Category filter.
    assert names(menu_items(category=sodas)) == ["Cherry Fizz", "Root Beer Float"]
    # Search matches name or description, case-insensitively.
    assert names(menu_items(q="vanilla")) == ["Vanilla Cookie", "Cherry Fizz"]
    # Whitelisted sorts.
    assert names(menu_items(sort="name")) == ["Cherry Fizz", "Root Beer Float", "Vanilla Cookie"]
    assert names(menu_items(sort="price")) == ["Vanilla Cookie", "Cherry Fizz", "Root Beer Float"]
    assert names(menu_items(sort="-price")) == ["Root Beer Float", "Cherry Fizz", "Vanilla Cookie"]
    # A sort outside the whitelist (including the retired "menu" sort) falls back to the default.
    assert names(menu_items(sort="slug")) == names(menu_items())
    assert names(menu_items(sort="menu")) == names(menu_items())


@pytest.mark.django_db
def test_category_tabs_count_matches_for_the_current_search():
    sodas = MenuCategoryFactory(name="Sodas", display_order=1)
    treats = MenuCategoryFactory(name="Treats", display_order=2)
    MenuCategoryFactory(name="Retired", display_order=3, is_active=False)
    make_item(name="Cherry Fizz", category=sodas, description="Vanilla cream")
    make_item(name="Lime Rickey", category=sodas, prices=["2.00", "2.50", "3.00"])  # several sizes, counted once
    make_item(name="Vanilla Cookie", category=treats)
    make_item(name="Brownie", category=treats)
    make_item(name="Vanilla Ghost", category=treats, is_active=False)

    # "All" tab first (category None), then every active category in menu order.
    assert category_tabs() == [(None, 4), (sodas, 2), (treats, 2)]
    # Counts follow the search; a category with no matches still gets a tab with 0.
    assert category_tabs(q="vanilla") == [(None, 2), (sodas, 1), (treats, 1)]
    assert category_tabs(q="brownie") == [(None, 1), (sodas, 0), (treats, 1)]


@pytest.mark.django_db
def test_starting_price_is_lowest_active_size_price():
    kids = SizeFactory(name="Kids", display_order=0)
    small = SizeFactory(name="Small", display_order=1)
    large = SizeFactory(name="Large", display_order=2)
    float_ = MenuItemFactory(name="Root Beer Float")
    MenuItemSizeFactory(item=float_, size=kids, price=Decimal("1.50"))
    MenuItemSizeFactory(item=float_, size=small, price=Decimal("3.25"))
    MenuItemSizeFactory(item=float_, size=large, price=Decimal("4.75"))
    retired_only = MenuItemFactory(name="Kids Only Fizz")
    MenuItemSizeFactory(item=retired_only, size=kids, price=Decimal("1.00"))

    kids.is_active = False
    kids.save()

    items = {item.name: item for item in menu_items()}
    # The archived Kids size no longer sets the "from" price.
    assert items["Root Beer Float"].starting_price == Decimal("3.25")
    # An item with no active sizes can't be ordered, so it is left off the menu.
    assert "Kids Only Fizz" not in items
