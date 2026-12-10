import factory

from accounts.tests.factories import UserFactory
from menu.tests.factories import AddInFactory, MenuItemSizeFactory
from orders.models import Order, OrderItem, OrderItemAddIn


class CartFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Order

    placed_by = factory.SubFactory(UserFactory)
    status = Order.Status.CART


class OrderItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = OrderItem

    order = factory.SubFactory(CartFactory)
    item_size = factory.SubFactory(MenuItemSizeFactory)
    quantity = 1


class OrderItemAddInFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = OrderItemAddIn

    order_item = factory.SubFactory(OrderItemFactory)
    add_in = factory.SubFactory(AddInFactory)
    quantity = 1


class OrderFactory(factory.django.DjangoModelFactory):
    """A placed online order (no lines unless added)."""

    class Meta:
        model = Order

    placed_by = factory.SubFactory(UserFactory)
    status = Order.Status.PLACED
