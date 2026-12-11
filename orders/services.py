"""Order workflows that touch several models. Each runs in one database transaction."""

import logging
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import PointsTransaction, RewardsAccount
from payments import gateway
from payments.models import GiftCard, Payment, ensure_payments_cover

from . import slots
from .models import CENT, Order, SlotOverride, StoreSettings, sold_out_message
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


@dataclass(frozen=True)
class InStoreSale:
    order: Order
    change_due: Decimal


IN_STORE_METHODS = (Payment.Method.CASH, Payment.Method.STORE_CARD)


def create_in_store_order(order_id, by, method=None, cash_received=None):
    """Send an employee's POS ticket to the board. Returns an InStoreSale.

    The ticket's gift card (if any) pays first and is redeemed for real; cash or the store terminal (`method`)
    covers the rest, recorded rather than charged. Rewards on the ticket spend the linked account's points, with
    the employee recorded. The ticket is re-checked (not empty, nothing sold out, points still enough), its prices
    and totals are snapshotted, and it goes straight to Preparing. Raises ValidationError with nothing changed.
    """
    if not by.is_employee_or_admin:
        raise PermissionDenied
    with transaction.atomic():
        order = Order.all_objects.select_for_update().get(pk=order_id)
        if order.placed_by_id != by.pk or order.order_type != Order.Type.IN_STORE:
            raise PermissionDenied
        if order.status != Order.Status.CART:
            raise ValidationError(f"Order #{order.pk} was already sent.")
        if not order.items.exists():
            raise ValidationError("Add an item to the ticket first.")
        unavailable = order.unavailable_names()
        if unavailable:
            raise ValidationError(sold_out_message(unavailable))
        reward_lines = _recheck_ticket_rewards(order)

        totals = order.calculate_totals()
        gift_card, gift_amount = _ticket_gift_card(order, totals.total)
        rest = totals.total - gift_amount
        change_due = Decimal("0.00")
        payments = [(Payment.Method.GIFT_CARD, gift_amount)] if gift_amount else []
        if rest:
            if method not in IN_STORE_METHODS:
                raise ValidationError("Choose cash or card.")
            if method == Payment.Method.CASH:
                change_due = cash_change_due(rest, cash_received)
            payments.append((method, rest))  # cash stores only the order's share, never the change
        ensure_payments_cover(totals.total, [amount for _method, amount in payments])

        order.snapshot_prices()
        order.subtotal, order.discount_total, order.tax, order.total = (
            totals.subtotal,
            totals.discount,
            totals.tax,
            totals.total,
        )
        order.save(update_fields=["subtotal", "discount_total", "tax", "total"])
        for payment_method, amount in payments:
            if payment_method == Payment.Method.GIFT_CARD:
                payment = Payment.objects.create(order=order, method=payment_method, amount=amount, gift_card=gift_card)
                gift_card.redeem(amount, payment)
            else:
                Payment.objects.create(order=order, method=payment_method, amount=amount)
        for line in reward_lines:
            order.rewards_account.add_points(
                -line.points_spent, PointsTransaction.Kind.REDEEM, created_by=by, order=order
            )
        if order.rewards_account_id and order.customer_name:
            # A walk-in's first name on file comes from their ticket. An existing name is never replaced here.
            RewardsAccount.objects.filter(pk=order.rewards_account_id, name="").update(name=order.customer_name)
        order.change_status(Order.Status.PREPARING, by=by)
        return InStoreSale(order, change_due)


def _ticket_gift_card(order, total):
    """The POS ticket's gift card (locked) and how much of `total` it pays, or (None, 0) without one."""
    if order.gift_card_id is None:
        return None, Decimal("0.00")
    card = GiftCard.objects.select_for_update().get(pk=order.gift_card_id)
    if not card.is_active or card.balance <= 0:
        raise ValidationError(f"Gift card {card.display_code} has no balance left. Remove it to send.")
    return card, min(card.balance, total)


def _recheck_ticket_rewards(order):
    """Raise ValidationError unless every reward on a POS ticket still fits its line and the linked account's
    points cover them. Returns those lines. Locks the account, so its points can't be spent twice at once."""
    lines = list(order.items.filter(reward_item__isnull=False).select_related("reward_item", "item_size__item"))
    if not lines:
        return []
    if order.rewards_account_id is None:
        raise ValidationError("Link the customer's rewards account to use rewards, or remove them.")
    for line in lines:
        if not line.reward_item.is_eligible_for(line.item_size):
            raise ValidationError(f"{line.reward_item.name} can't be used on {line.item_size.item.name}. Remove it.")
    balance = RewardsAccount.objects.select_for_update().get(pk=order.rewards_account_id).points_balance
    needed = sum(line.points_spent for line in lines)
    if needed > balance:
        raise ValidationError(f"The rewards on this ticket need {needed} points, but the account has {balance}.")
    return lines


def cash_change_due(amount_due, cash_received):
    """Change to hand back for `cash_received` against `amount_due`. Raises ValidationError if it's not enough."""
    if cash_received is None:
        raise ValidationError("Enter the cash received.")
    cash_received = Decimal(cash_received).quantize(CENT)
    if cash_received < amount_due:
        raise ValidationError(f"${cash_received} doesn't cover ${amount_due}. Take ${amount_due - cash_received} more.")
    return cash_received - amount_due


def cancel_order(order_id, by, reason):
    """Cancel an active order and refund everything paid for it. Staff only; a reason is required.

    Card payments are refunded through the processor first; if one is refused, the cancel stops with nothing
    changed (ValidationError). Then the spent points and gift card balance come back with ledger rows, every
    payment gets a matching negative row (cash and terminal rows tell staff what to hand back), and the cancel
    is recorded with its reason. Afterward the order's payments add up to $0.
    """
    if not by.is_employee_or_admin:
        raise PermissionDenied
    reason = (reason or "").strip()
    with transaction.atomic():
        order = Order.objects.select_for_update().select_related("rewards_account").get(pk=order_id)
        if not order.can_cancel:
            raise ValidationError(f"Order #{order.pk} is {order.get_status_display().lower()} and can't be cancelled.")
        if not reason:
            raise ValidationError("Enter a reason for cancelling.")
        payments = list(order.payments.filter(amount__gt=0).select_related("gift_card"))
        for payment in payments:
            if payment.method == Payment.Method.STRIPE_CARD:
                _refund_card_for_cancel(order, payment)
        for payment in payments:
            refund = Payment.objects.create(
                order=order,
                method=payment.method,
                amount=-payment.amount,
                gift_card=payment.gift_card,
                card_last4=payment.card_last4,
                processor_id=payment.processor_id,
            )
            if payment.gift_card_id:
                payment.gift_card.refund(payment.amount, refund)
        spent = -sum(
            order.points_transactions.filter(kind=PointsTransaction.Kind.REDEEM).values_list("points", flat=True)
        )
        if spent:
            order.rewards_account.add_points(spent, PointsTransaction.Kind.ADJUST, created_by=by, order=order)
        order.change_status(Order.Status.CANCELLED, by=by, reason=reason)
        return order


def _refund_card_for_cancel(order, payment):
    """Refund a card payment through the processor. A pending refund counts; a failed one stops the cancel.

    The idempotency key is fixed per payment: if a later step fails and rolls back after the card was refunded,
    retrying the cancel gets that same refund back instead of a second one (or an 'already refunded' error).
    The processor call happens inside the cancel's transaction, which briefly holds SQLite's write lock; fine at
    this shop's scale.
    """
    result = gateway.refund(
        payment.processor_id, int(payment.amount * 100), idempotency_key=f"cancel-payment-{payment.pk}"
    )
    if not result.accepted:
        logger.error("Cancelling order %s: refund of %s failed: %s", order.pk, payment.processor_id, result.error)
        raise ValidationError(
            f"The card refund of ${payment.amount} didn't go through, so order #{order.pk} wasn't cancelled. "
            "Try again, or refund it from the Stripe dashboard."
        )


def complete_card_payment(order_id, processor_id):
    """Place a cart once its card payment has gone through. Safe to call more than once.

    Needs only the order id and the processor's payment id (the return page passes them; a webhook could too).
    """
    existing = Payment.objects.filter(processor_id=processor_id, amount__gt=0, order_id=order_id).first()
    if existing:
        return existing.order  # already recorded: a reload of the return page
    result = gateway.get_payment(processor_id)
    if result.status == gateway.ERROR:  # couldn't read it: don't blame the order
        raise PlacementError(_not_paid_message(result))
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


def pause_online_orders_today(by, now=None):
    """Close online ordering from the current slot to the end of today (admins only).

    The pause is one 0-capacity SlotOverride. Today's overrides that are still to come are folded into it: one in
    progress is cut short at the pause, later ones are deleted. Bookings already made are kept. Tomorrow is
    untouched. Returns the pause; raises ValidationError if today has no slots left.
    """
    if by.role != by.Role.ADMIN:
        raise PermissionDenied
    now = timezone.localtime(now) if now else slots.local_now()
    today = now.date()
    starts = sorted(slots.day_capacities(today, StoreSettings.load()))
    start = slots.floor_to_slot(now)
    if not starts or starts[-1] < start:
        raise ValidationError("Online ordering is already closed for the rest of today.")
    start = max(start, starts[0])  # before opening, the pause starts at opening
    end = starts[-1] + slots.SLOT
    with transaction.atomic():
        # Today's overrides must not overlap the pause: keep the part of one in progress that's
        # already past, and drop later ones (the pause covers them).
        later = SlotOverride.objects.filter(date=today, end_time__gt=start.time())
        later.filter(start_time__gte=start.time()).delete()
        later.update(end_time=start.time())
        pause = SlotOverride(
            date=today,
            start_time=start.time(),
            end_time=end.time(),
            max_orders=0,
            reason="Online orders paused",
            created_by=by,
        )
        pause.full_clean()
        pause.save()
        return pause
