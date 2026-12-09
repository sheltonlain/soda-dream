import factory

from accounts.tests.factories import UserFactory
from menu.tests.factories import MenuItemSizeFactory
from orders.models import Order, OrderItem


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
