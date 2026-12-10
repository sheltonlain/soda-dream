"""Order workflows that touch several models. Each runs in one database transaction."""

from django.core.exceptions import ValidationError
from django.db import transaction

from payments.models import Payment

from .models import Order
from .slots import available_slots


class PlacementError(Exception):
    """The order can't be placed; the message is safe to show the customer. Nothing was changed."""


def place_online_order(order_id):
    """Place a customer's cart, paid by the gift card chosen on it. Safe to call more than once.

    Needs only the order id (every checkout choice is saved on the cart), so a payment return or a
    later webhook can run it without the customer's session. The order row is locked first, so
    concurrent calls wait; once the order is no longer a cart, a call does nothing and returns it.
    """
    with transaction.atomic():
        order = Order.all_objects.select_for_update().select_related("placed_by", "gift_card").get(pk=order_id)
        if order.status != Order.Status.CART:
            return order
        user = order.placed_by
        account = getattr(user, "rewards_account", None)
        _recheck(order, user)

        totals = order.calculate_totals()
        gift_amount = order.gift_card_amount(totals.total, account)
        if gift_amount < totals.total:
            raise PlacementError("Your gift card no longer covers the total. Nothing was charged.")

        order.snapshot_prices()
        order.subtotal, order.discount_total, order.tax, order.total = (
            totals.subtotal,
            totals.discount,
            totals.tax,
            totals.total,
        )
        order.rewards_account = account
        order.customer_name = user.get_full_name() or user.get_username()
        order.save(update_fields=["subtotal", "discount_total", "tax", "total", "rewards_account", "customer_name"])

        if gift_amount:
            payment = Payment.objects.create(
                order=order, method=Payment.Method.GIFT_CARD, amount=gift_amount, gift_card=order.gift_card
            )
            order.gift_card.redeem(gift_amount, payment)
        order.change_status(Order.Status.PLACED, by=user)
        return order


def _recheck(order, user):
    """Raise PlacementError unless the cart can still be placed: re-checked inside the placing transaction."""
    if user.needs_phone_verification:
        raise PlacementError("Verify your phone to check out.")
    lines = list(
        order.items.select_related("item_size__item__category", "item_size__size").prefetch_related(
            "add_ins__add_in__category"
        )
    )
    if not lines:
        raise PlacementError("Your cart is empty.")
    for line in lines:
        try:
            line.item_size.ensure_orderable()
        except ValidationError as e:
            raise PlacementError(f"{' '.join(e.messages)} Nothing was charged.") from e
        unavailable = line.unavailable_add_ins()
        if unavailable:
            raise PlacementError(f"Sorry, {unavailable[0].add_in.name} is sold out. Nothing was charged.")
    if order.pickup_time not in {slot.start for slot in available_slots()}:
        raise PlacementError("Your pickup time is no longer available. Pick another. Nothing was charged.")
