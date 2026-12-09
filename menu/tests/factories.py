from decimal import Decimal

import factory

from menu.models import MenuCategory, MenuItem, MenuItemSize, Size


class MenuCategoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = MenuCategory
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Category {n}")
    display_order = factory.Sequence(lambda n: n)


class SizeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Size
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Size {n}")
    display_order = factory.Sequence(lambda n: n)


class MenuItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = MenuItem
        django_get_or_create = ("name",)

    category = factory.SubFactory(MenuCategoryFactory)
    name = factory.Sequence(lambda n: f"Item {n}")
    description = "A tasty treat."


class MenuItemSizeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = MenuItemSize
        django_get_or_create = ("item", "size")

    item = factory.SubFactory(MenuItemFactory)
    size = factory.SubFactory(SizeFactory)
    price = Decimal("3.00")


def make_item(prices=(Decimal("3.00"),), **kwargs):
    """Create a menu item with one size per price (sizes "S0", "S1", ...)."""
    item = MenuItemFactory(**kwargs)
    for i, price in enumerate(prices):
        MenuItemSizeFactory(item=item, size=SizeFactory(name=f"S{i}", display_order=i), price=Decimal(price))
    return item
