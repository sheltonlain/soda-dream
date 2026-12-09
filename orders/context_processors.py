from django.db.models import Sum

from accounts.models import User

from .models import Order, OrderItem


def cart(request):
    """Number of items in the customer's cart, for the navbar Cart button."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or user.role != User.Role.CUSTOMER:
        return {}
    count = OrderItem.objects.filter(order__placed_by=user, order__status=Order.Status.CART).aggregate(
        n=Sum("quantity")
    )["n"]
    return {"cart_count": count or 0}
