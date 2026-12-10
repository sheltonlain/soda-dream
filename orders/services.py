"""Order workflows that touch several models. Each runs in one database transaction."""

import logging
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from accounts.models import PointsTransaction, RewardsAccount
from payments import gateway
from payments.models import Payment

from .models import CENT, Order
from .slots import available_slots

logger = logging.getLogger(__name__)


class PlacementError(Exception):
    """The order can't be placed; the message is safe to show the customer. Nothing was changed."""


@dataclass(frozen=True)
class CardCharge:
    """A card payment the processor has already approved, to be recorded on the order."""

    processor_id: str
    amount: Decimal
    card_last4: str = ""


def place_online_order(order_id, card=None):
    """Place a customer's cart, paid by the gift card chosen on it plus an approved `card` charge, if any.

    Safe to call more than once.

    Needs only the order id (every checkout choice is saved on the cart), so a payment return or a
    later webhook can run it without the customer's session. The order row is locked first, so
    concurrent calls wait; once the order is no longer a cart, a call does nothing and returns it.
    """
    with transaction.atomic():
        order = Order.all_objects.select_for_update().select_related("placed_by", "gift_card").get(pk=order_id)
        if order.status != Order.Status.CART:
            if card and not order.payments.filter(processor_id=card.processor_id, amount__gt=0).exists():
                # Paid again for an order already placed another way (another tab): this charge gets refunded.
                raise PlacementError("This order was already placed.")
            return order
        user = order.placed_by
        account = getattr(user, "rewards_account", None)
        _recheck(order, user)
        reward_lines = _recheck_rewards(order, account)

        totals = order.calculate_totals()
        gift_amount = order.gift_card_amount(totals.total, account)
        card_amount = card.amount if card else Decimal("0.00")
        if card is None and gift_amount < totals.total:
            raise PlacementError("Your gift card no longer covers the total. Nothing was charged.")
        if card is not None and gift_amount + card_amount != totals.total:
            raise PlacementError(
                "Your order total changed while you were paying. Please check your order and pay again."
            )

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
        if card_amount:
            Payment.objects.create(
                order=order,
                method=Payment.Method.STRIPE_CARD,
                amount=card_amount,
                processor_id=card.processor_id,
                card_last4=card.card_last4,
            )
        for line in reward_lines:
            account.add_points(-line.points_spent, PointsTransaction.Kind.REDEEM, created_by=user, order=order)
        order.change_status(Order.Status.PLACED, by=user)
        return order


def _recheck_rewards(order, account):
    """Raise PlacementError unless every reward still fits its line and the balance covers them. Returns those lines.

    Locks the rewards account, so two orders placed at once can't both spend the same points.
    """
    lines = list(order.items.filter(reward_item__isnull=False).select_related("reward_item", "item_size__item"))
    if not lines:
        return []
    if account is None:
        raise PlacementError("Verify your phone to use rewards. Nothing was charged.")
    for line in lines:
        if not line.reward_item.is_eligible_for(line.item_size):
            raise PlacementError(
                f"{line.reward_item.name} can't be used on {line.item_size.item.name} anymore. "
                "Remove it to check out. Nothing was charged."
            )
    balance = RewardsAccount.objects.select_for_update().get(pk=account.pk).points_balance
    if sum(line.points_spent for line in lines) > balance:
        raise PlacementError("You don't have enough points for your rewards anymore. Nothing was charged.")
    return lines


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


def complete_card_payment(order_id, processor_id):
    """Place a cart once its card payment has gone through. Safe to call more than once.

    Needs only the order id and the processor's payment id (the return page passes them; a webhook could too).
    """
    existing = Payment.objects.filter(processor_id=processor_id, amount__gt=0, order_id=order_id).first()
    if existing:
        return existing.order  # already recorded: a reload of the return page
    result = gateway.get_payment(processor_id)
    if result.order_id != order_id:
        raise PlacementError("That payment doesn't belong to this order.")
    if not result.succeeded:
        raise PlacementError(_not_paid_message(result))
    charge = CardCharge(processor_id, (Decimal(result.amount_cents) / 100).quantize(CENT), result.card_last4)
    try:
        return place_online_order(order_id, card=charge)
    except PlacementError as e:
        raise PlacementError(_refund_card(charge, str(e))) from e


NOTHING_CHARGED = " Nothing was charged."


def _not_paid_message(result):
    if result.status == gateway.ERROR:
        return "We couldn't confirm your card payment. Please try again."
    if result.status == "processing":
        return "Your card payment is still processing. Please check back in a minute."
    return "Your card payment didn't go through. Nothing was charged. Please try another card."


def _refund_card(charge, reason):
    """Refund a card charge whose order couldn't be placed. Returns the message to show the customer."""
    reason = reason.removesuffix(NOTHING_CHARGED)
    refund = gateway.refund(charge.processor_id, int(charge.amount * 100))
    if refund.accepted:
        return f"{reason} We refunded ${charge.amount} to your card."
    logger.error("Order not placed and refund of %s failed: %s", charge.processor_id, refund.error)
    return f"{reason} We couldn't refund your card automatically. Please ask staff for help."
