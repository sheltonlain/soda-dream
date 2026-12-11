from datetime import datetime, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.dateformat import format as date_format
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django_htmx.http import reswap, retarget, trigger_client_event

from accounts.permissions import CUSTOMER_ROLES, STAFF_ROLES, role_required
from menu.models import RewardItem
from payments import gateway
from payments.models import GiftCard

from .forms import CartLineForm, CustomerOrderFilterForm, StaffOrderFilterForm
from .models import Order, OrderItem, StoreSettings
from .queries import board_orders, customer_orders, staff_orders
from .services import PlacementError, cancel_order, complete_card_payment, place_online_order
from .slots import available_slots, is_open_now, local_now, next_opening

VISIBLE_SLOTS = 16  # four rows of four per day; "Show more times" reveals the rest

# Sent with every response that changes the cart or a checkout choice; the checkout summary reloads on it.
CHECKOUT_CHANGED = "checkout-changed"
# Sent when a reward is applied or removed; the checkout's cart and summary reload on it.
REWARDS_CHANGED = "rewards-changed"


def _on_checkout_page(request):
    """True when an HTMX cart change comes from the checkout page, which shows the cart without its footer."""
    current = request.htmx.current_url_abs_path if request.htmx else None
    return bool(current) and current.startswith(reverse("orders:checkout"))


def _cart_context(user, error=None, on_checkout=False, notice=None):
    cart = Order.existing_cart(user)
    lines = (
        cart.items.select_related("item_size__item__category", "item_size__size", "reward_item").prefetch_related(
            "add_ins__add_in__category"
        )
        if cart
        else []
    )
    return {
        "cart": cart,
        "lines": lines,
        "subtotal": cart.calculate_subtotal() if cart else None,
        "error": error,
        "notice": notice,
        "on_checkout": on_checkout,
    }


def _render_cart(request, error=None, notice=None):
    """The cart partial for HTMX requests, else back to the full cart page."""
    if not request.htmx:
        if error:
            messages.error(request, error)
        if notice:
            messages.warning(request, notice)
        return redirect("orders:cart")
    context = _cart_context(request.user, error, _on_checkout_page(request), notice)
    response = render(request, "orders/_cart.html", context)
    return trigger_client_event(response, CHECKOUT_CHANGED)


def _own_cart_line(request, pk):
    """A line in the current user's own cart; anything else is a 404."""
    return get_object_or_404(
        OrderItem.objects.select_related("order", "item_size__item__category", "item_size__size"),
        pk=pk,
        order__placed_by=request.user,
        order__status=Order.Status.CART,
    )


def _error_text(e):
    return " ".join(e.messages)


@never_cache  # Back after placing an order must reload, not show the old cart from the browser's cache
@role_required(*CUSTOMER_ROLES)
def cart(request):
    partial = request.htmx and not request.htmx.history_restore_request
    context = _cart_context(request.user, on_checkout=bool(partial) and _on_checkout_page(request))
    response = render(request, "orders/_cart.html" if partial else "orders/cart.html", context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@role_required(*CUSTOMER_ROLES)
@require_POST
def cart_line_quantity(request, pk):
    line = _own_cart_line(request, pk)
    try:
        line.set_quantity(int(request.POST.get("quantity", "")))
    except ValueError:
        return _render_cart(request, "Enter a whole number.")
    except ValidationError as e:
        return _render_cart(request, _error_text(e))
    return _render_cart(request)


@role_required(*CUSTOMER_ROLES)
@require_POST
def cart_line_remove(request, pk):
    _own_cart_line(request, pk).delete()
    return _render_cart(request)


@role_required(*CUSTOMER_ROLES)
def cart_line_edit(request, pk):
    """Change a line's size and quantity. HTMX swaps the editor into the cart row."""
    line = _own_cart_line(request, pk)
    item = line.item_size.item
    if request.method == "POST":
        form = CartLineForm(item, request.POST)
        if form.is_valid():
            try:
                removed = line.change(form.cleaned_data["size"], form.cleaned_data["quantity"], form.add_ins())
            except ValidationError as e:
                form.add_error(None, e)
            else:
                notice = (
                    f"{removed.name} no longer fits {line.item_size.item.name}, so it was removed." if removed else None
                )
                return _render_cart(request, notice=notice)
    else:
        form = CartLineForm(
            item,
            initial={"size": line.item_size_id, "quantity": line.quantity},
            add_ins=line.add_in_quantities(),
        )
    context = {"line": line, "item": item, "form": form}
    if not request.htmx:
        return render(request, "orders/cart_line_edit.html", {**context, "full_page": True})
    response = render(request, "orders/_cart_line_edit.html", context)
    if request.method == "POST":
        # The edit form posts with the whole cart as its target; errors go back into the row instead.
        response = reswap(retarget(response, f"#line-{line.pk}"), "outerHTML")
    return response


# --- Checkout ------------------------------------------------------------------------------------


def _time_label(moment):
    return date_format(timezone.localtime(moment), "g:i A")


def _day_label(moment, now):
    """'Today', 'Tomorrow', or the weekday name."""
    day = timezone.localtime(moment).date()
    if day == now.date():
        return "Today"
    if day == now.date() + timedelta(days=1):
        return "Tomorrow"
    return date_format(timezone.localtime(moment), "l")


def pickup_label(moment, now):
    """'today 2:30 PM' or 'tomorrow 7:00 AM'."""
    return f"{_day_label(moment, now).lower()} {_time_label(moment)}"


def _reopen_label(now):
    """'Friday at 7:00 AM', or None when no opening is scheduled within a week."""
    opening = next_opening(now)
    if opening is None:
        return None
    return f"{date_format(timezone.localtime(opening), 'l')} at {_time_label(opening)}"


def _visible_slot_count(rows):
    """How many of a day's times to show: the first rows, or all of them when the chosen time is further down."""
    chosen = next((i for i, row in enumerate(rows) if row["selected"]), None)
    if chosen is not None and chosen >= VISIBLE_SLOTS:
        return len(rows)
    return min(VISIBLE_SLOTS, len(rows))


def _store_note(slots, now):
    """A note when only tomorrow can be booked: the store is closed, or today's times have run out. Else None."""
    if not slots or any(timezone.localtime(slot.start).date() == now.date() for slot in slots):
        return None  # today is bookable (an override may keep it open late), or the "no pickup times" message shows
    if is_open_now(now):
        return "No more pickup times today. You can place an order for pickup tomorrow."
    return "The store is closed right now. You can place an order for pickup tomorrow."


def _pickup_context(cart, slots, now, error=None):
    """Slot buttons grouped by day for the pickup section. Clears a saved pickup time that is no longer available."""
    notice = None
    if cart and cart.pickup_time and cart.pickup_time not in {slot.start for slot in slots}:
        notice = f"Your pickup time {pickup_label(cart.pickup_time, now)} is no longer available. Pick another."
        cart.set_pickup_time(None, slots)
    chosen = cart.pickup_time if cart else None
    days = {}
    for slot in slots:
        days.setdefault(_day_label(slot.start, now), []).append({"slot": slot, "selected": slot.start == chosen})
    slot_days = []
    for label, rows in days.items():
        visible = _visible_slot_count(rows)
        for i, row in enumerate(rows):
            row["hidden"] = i >= visible
        slot_days.append({"label": label, "rows": rows, "hidden_count": len(rows) - visible})
    return {
        "slot_days": slot_days,
        "store_note": _store_note(slots, now),
        "pickup_notice": notice,
        "pickup_error": error,
        "reopen": None if slots else _reopen_label(now),
    }


def _rewards_account(user):
    return getattr(user, "rewards_account", None)


def _summary_context(user, cart, slots, now):
    settings_row = StoreSettings.load()
    totals = cart.calculate_totals(settings_row.tax_rate) if cart else None
    gift_amount = cart.gift_card_amount(totals.total, _rewards_account(user)) if cart else None
    return {
        "totals": totals,
        "gift_card_amount": gift_amount,
        "amount_due": totals.total - gift_amount if cart else None,
        "card_payments_available": gateway.is_configured(),
        "amount_due_cents": int((totals.total - gift_amount) * 100) if cart else 0,
        "tax_percent": (settings_row.tax_rate * 100).normalize(),
        "blocker": cart.checkout_blocker(user, slots) if cart else "Your cart is empty.",
        "cart": cart,
        "pickup_label": pickup_label(cart.pickup_time, now) if cart and cart.pickup_time else None,
    }


@never_cache  # Back after placing an order must reload, not show the old cart from the browser's cache
@role_required(*CUSTOMER_ROLES)
@require_GET
def checkout(request):
    """One checkout page: pickup time, editable cart, rewards and gift card, totals, payment."""
    now = local_now()
    slots = available_slots(now)
    context = _cart_context(request.user, on_checkout=True)
    cart = context["cart"]
    context.update(_pickup_context(cart, slots, now))
    context.update(_rewards_context(request.user, cart))
    context.update(_gift_card_context(request.user, cart))
    context.update(_summary_context(request.user, cart, slots, now))
    context["stripe_publishable_key"] = gateway.publishable_key() if context["card_payments_available"] else ""
    return render(request, "orders/checkout.html", context)


@role_required(*CUSTOMER_ROLES)
@require_GET
def checkout_summary(request):
    """Totals and the Pay button. The checkout page reloads this after every change."""
    now = local_now()
    cart = Order.existing_cart(request.user)
    context = _summary_context(request.user, cart, available_slots(now), now)
    return render(request, "orders/_checkout_summary.html", context)


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_pickup(request):
    """Save the chosen pickup slot on the cart."""
    now = local_now()
    slots = available_slots(now)
    cart = Order.existing_cart(request.user)
    error = None
    if cart is None:
        error = "Your cart is empty."
    else:
        try:
            cart.set_pickup_time(datetime.fromisoformat(request.POST.get("pickup", "")), slots)
        except ValueError:
            error = "Pick one of the times shown."
        except ValidationError as e:
            error = _error_text(e)
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:checkout")
    response = render(request, "orders/_checkout_pickup.html", _pickup_context(cart, slots, now, error))
    return trigger_client_event(response, CHECKOUT_CHANGED)


def _rewards_context(user, cart, error=None):
    """The rewards section: the customer's points, rewards applied to cart lines, and rewards each line can take."""
    account = _rewards_account(user)
    can_use = account is not None and not user.needs_phone_verification
    context = {"can_use_rewards": can_use, "reward_error": error, "reward_lines": [], "points_balance": 0}
    if not (can_use and cart):
        return context
    available = account.points_balance - cart.points_applied()
    rewards = list(RewardItem.objects.active())
    lines = cart.items.select_related("item_size__item__category", "item_size__size", "reward_item")
    reward_lines = []
    for line in lines:
        options = []
        if not line.reward_item_id:
            options = [
                {"reward": r, "affordable": r.points_cost <= available, "needed": r.points_needed(available)}
                for r in rewards
                if r.is_eligible_for(line.item_size)
            ]
        if line.reward_item_id or options:
            reward_lines.append({"line": line, "options": options})
    context.update(
        {
            "reward_lines": reward_lines,
            "points_balance": account.points_balance,
            "points_applied": account.points_balance - available,
            "points_available": available,
        }
    )
    return context


def _render_rewards(request, cart, error=None):
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:checkout")
    response = render(request, "orders/_checkout_rewards.html", _rewards_context(request.user, cart, error))
    return trigger_client_event(response, REWARDS_CHANGED) if error is None else response


@role_required(*CUSTOMER_ROLES)
@require_GET
def checkout_rewards(request):
    """The rewards section. The checkout page reloads it after every cart change."""
    return render(
        request,
        "orders/_checkout_rewards.html",
        _rewards_context(request.user, Order.existing_cart(request.user)),
    )


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_reward_apply(request, pk):
    """Use a reward on one item of a cart line. Its points are spent when the order is placed."""
    line = _own_cart_line(request, pk)
    reward = RewardItem.objects.active().filter(pk=request.POST.get("reward") or 0).first()
    if reward is None:
        return _render_rewards(request, line.order, "That reward isn't available anymore.")
    try:
        line.apply_reward(reward, _rewards_account(request.user), request.user)
    except ValidationError as e:
        return _render_rewards(request, line.order, _error_text(e))
    return _render_rewards(request, line.order)


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_reward_remove(request, pk):
    """Take the reward off a cart line."""
    line = _own_cart_line(request, pk)
    line.remove_reward()
    return _render_rewards(request, line.order)


def _gift_card_context(user, cart, error=None):
    """Saved gift cards for the gift card section. Clears a chosen card that can no longer be used."""
    account = _rewards_account(user)
    notice = None
    if cart and cart.gift_card and not cart.gift_card.is_usable_by(account):
        notice = f"Gift card ••••{cart.gift_card.last4} can't be used anymore, so it was removed."
        cart.set_gift_card(None, account)
    cards = GiftCard.objects.visible_to(user).usable() if account else GiftCard.objects.none()
    return {
        "gift_cards": cards,
        "chosen_gift_card_id": cart.gift_card_id if cart else None,
        "gift_card_notice": notice,
        "gift_card_error": error,
        "can_use_gift_cards": account is not None and not user.needs_phone_verification,
    }


def _render_gift_cards(request, cart, error=None):
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:checkout")
    response = render(request, "orders/_checkout_gift_card.html", _gift_card_context(request.user, cart, error))
    return trigger_client_event(response, CHECKOUT_CHANGED)


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_gift_card(request):
    """Choose one of the customer's saved gift cards for this order, or none."""
    cart = Order.existing_cart(request.user)
    if cart is None:
        return _render_gift_cards(request, cart, "Your cart is empty.")
    account = _rewards_account(request.user)
    chosen = request.POST.get("gift_card", "")
    card = None
    if chosen:
        card = GiftCard.objects.visible_to(request.user).filter(pk=chosen).first() if chosen.isdigit() else None
        if card is None:
            return _render_gift_cards(request, cart, "Pick one of your gift cards.")
    try:
        cart.set_gift_card(card, account)
    except ValidationError as e:
        return _render_gift_cards(request, cart, _error_text(e))
    return _render_gift_cards(request, cart)


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_gift_card_add(request):
    """Add a gift card by code: save it to the customer's account and use it for this order."""
    cart = Order.existing_cart(request.user)
    account = _rewards_account(request.user)
    if cart is None:
        return _render_gift_cards(request, cart, "Your cart is empty.")
    if account is None or request.user.needs_phone_verification:
        return _render_gift_cards(request, cart, "Verify your phone to add a gift card.")
    try:
        card = GiftCard.find(request.POST.get("code", ""))
        card.claim(account)
        cart.set_gift_card(card, account)
    except PermissionDenied:
        return _render_gift_cards(request, cart, "That gift card belongs to another account. Please ask staff.")
    except ValidationError as e:
        return _render_gift_cards(request, cart, _error_text(e))
    return _render_gift_cards(request, cart)


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_place(request):
    """Place an order the gift card covers in full. A repeat post (double-click) shows the same order."""
    order = get_object_or_404(Order.all_objects, pk=request.POST.get("order") or 0, placed_by=request.user)
    if order.status == Order.Status.CART:
        blocker = order.checkout_blocker(request.user, available_slots(local_now()))
        if blocker:
            messages.error(request, blocker)
            return redirect("orders:checkout")
        try:
            order = place_online_order(order.pk)
        except PlacementError as e:
            messages.error(request, str(e))
            return redirect("orders:checkout")
    return redirect(_complete_url(order))


def _complete_url(order):
    return f"{reverse('orders:checkout_complete')}?order={order.pk}"


@role_required(*CUSTOMER_ROLES)
@require_POST
def checkout_pay(request):
    """Start (or update) the card payment for what's left after the gift card. Answers JSON for the card form.

    Re-checks the cart first. Returns {"client_secret", "return_url"} for the browser to confirm the payment,
    {"redirect"} when this cart was already paid, or {"error"}.
    """
    now = local_now()
    cart = Order.existing_cart(request.user)
    if cart is None:
        return JsonResponse({"error": "Your cart is empty."}, status=400)
    blocker = cart.checkout_blocker(request.user, available_slots(now))
    if blocker:
        return JsonResponse({"error": blocker}, status=400)
    if not gateway.is_configured():
        return JsonResponse({"error": "Card payments are unavailable right now."}, status=400)
    summary = _summary_context(request.user, cart, available_slots(now), now)
    if summary["amount_due_cents"] <= 0:
        return JsonResponse({"error": "Your gift card covers the total. Place your order instead."}, status=400)

    result = gateway.prepare_payment(summary["amount_due_cents"], cart.pk, cart.processor_payment_id)
    if result.status == gateway.ERROR:
        return JsonResponse({"error": result.error}, status=502)
    cart.set_processor_payment_id(result.processor_id)
    if result.succeeded:  # paid earlier, but the browser never came back: place it now
        try:
            order = complete_card_payment(cart.pk, result.processor_id)
        except PlacementError as e:
            return JsonResponse({"error": str(e)}, status=409)
        return JsonResponse({"redirect": _complete_url(order)})
    return JsonResponse(
        {"client_secret": result.client_secret, "return_url": request.build_absolute_uri(_complete_url(cart))}
    )


@role_required(*CUSTOMER_ROLES)
@require_GET
def checkout_complete(request):
    """Order confirmation, and the card payment's return URL.

    Coming back from the card form, the URL carries the processor's payment id: the payment is checked on the
    server and the order placed, then the page redirects to the plain confirmation URL. Showing the order never
    places it again.
    """
    order_id = request.GET.get("order", "")
    processor_id = request.GET.get("payment_intent", "")
    if processor_id:
        order = get_object_or_404(Order.all_objects, pk=order_id if order_id.isdigit() else 0, placed_by=request.user)
        try:
            order = complete_card_payment(order.pk, processor_id)
        except PlacementError as e:
            messages.error(request, str(e))
            return redirect("orders:checkout")
        return redirect(_complete_url(order))
    order = get_object_or_404(
        Order.objects.select_related("rewards_account"),
        pk=order_id if order_id.isdigit() else 0,
        placed_by=request.user,
    )
    lines = order.items.select_related("item_size__item", "item_size__size", "reward_item").prefetch_related(
        "add_ins__add_in"
    )
    return render(
        request,
        "orders/checkout_complete.html",
        {
            "order": order,
            "lines": lines,
            "payments": order.payments.select_related("gift_card"),
            "pickup_label": pickup_label(order.pickup_time, local_now()) if order.pickup_time else None,
        },
    )


# --- Customer orders -----------------------------------------------------------------------------

ORDERS_PAGE_SIZE = 10

TRACKER_STEPS = [
    (Order.Status.PLACED, "Placed"),
    (Order.Status.PREPARING, "Preparing"),
    (Order.Status.READY, "Ready"),
    (Order.Status.PICKED_UP, "Picked up"),
]


def _tracker_context(order):
    """The order and its tracker steps, each marked done once the order has reached it."""
    statuses = [status for status, _label in TRACKER_STEPS]
    reached = statuses.index(order.status) if order.status in statuses else -1
    return {
        "order": order,
        "steps": [{"label": label, "done": i <= reached} for i, (_status, label) in enumerate(TRACKER_STEPS)],
    }


def _order_when_label(order, now):
    """When a customer's order is (or was) due: 'today 2:30 PM' while in progress, else its date."""
    if order.pickup_time is None:
        return "In store"
    if order.is_in_progress:
        return pickup_label(order.pickup_time, now)
    return date_format(timezone.localtime(order.pickup_time), "M j, Y · g:i A")


@role_required(*CUSTOMER_ROLES)
@require_GET
def my_orders(request):
    """The customer's Orders page: live trackers for orders in progress, then every order with a status filter.

    HTMX requests (filter and page changes) get only the order list partial.
    """
    now = local_now()
    form = CustomerOrderFilterForm(request.GET)
    status = form.status_filter()
    page_obj = Paginator(
        customer_orders(request.user, status).prefetch_related("items__item_size__item"), ORDERS_PAGE_SIZE
    ).get_page(request.GET.get("page"))
    for order in page_obj:
        order.when_label = _order_when_label(order, now)
    context = {
        "form": form,
        "status": status,
        "status_label": Order.Status(status).label if status else "",
        "page_obj": page_obj,
    }
    partial = request.htmx and not request.htmx.history_restore_request
    if not partial:
        in_progress = (
            Order.objects.visible_to(request.user)
            .filter(status__in=Order.ADVANCE_STEPS)
            .order_by(Coalesce("pickup_time", "created_at"), "pk")
        )
        context["trackers"] = [
            {**_tracker_context(order), "when_label": _order_when_label(order, now)} for order in in_progress
        ]
        context["has_rewards_account"] = _rewards_account(request.user) is not None
    response = render(request, "orders/_order_list.html" if partial else "orders/my_orders.html", context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@role_required(*CUSTOMER_ROLES)
@require_GET
def order_detail(request, pk):
    """A receipt for one of the customer's orders, with its live tracker while it's in progress."""
    order = get_object_or_404(Order.objects.visible_to(request.user).select_related("rewards_account"), pk=pk)
    cancel = order.status_changes.filter(to_status=Order.Status.CANCELLED).last()
    context = {
        **_tracker_context(order),
        "lines": order.items.select_related("item_size__item", "item_size__size", "reward_item").prefetch_related(
            "add_ins__add_in"
        ),
        "payments": order.payments.select_related("gift_card"),
        "when_label": _order_when_label(order, local_now()),
        "cancel_reason": cancel.reason if cancel else "",
    }
    return render(request, "orders/order_detail.html", context)


@role_required(*CUSTOMER_ROLES)
@require_GET
def order_tracker(request, pk):
    """The live status tracker for one of the customer's orders. Polled while the order is in progress."""
    order = get_object_or_404(Order.objects.visible_to(request.user), pk=pk)
    return render(request, "orders/_tracker.html", _tracker_context(order))


# --- Staff board ---------------------------------------------------------------------------------

# Sent after a status change; an open detail drawer reloads itself on it.
BOARD_CHANGED = "board-changed"
# Sent after a cancel from the drawer; the board's columns reload on it (the drawer is already the response).
ORDER_CANCELLED = "order-cancelled"

BOARD_COLUMNS = [
    (Order.Status.PLACED, "Placed"),
    (Order.Status.PREPARING, "Preparing"),
    (Order.Status.READY, "Ready for pickup"),
]


def _board_time_label(order, now):
    """The big time on a board card: '2:30 PM' for today, 'Tomorrow 7:00 AM' otherwise, 'Walk-in' for in-store."""
    if order.pickup_time is None:
        return "Walk-in"
    if timezone.localtime(order.pickup_time).date() == now.date():
        return _time_label(order.pickup_time)
    return f"{_day_label(order.pickup_time, now)} {_time_label(order.pickup_time)}"


def _board_context(find, error=None):
    find = (find or "").strip()
    now = local_now()
    window_minutes = StoreSettings.load().upcoming_window_minutes
    window = timedelta(minutes=window_minutes)
    orders = list(board_orders(find))
    for order in orders:
        order.show_new = order.is_new(now)
        order.time_label = _board_time_label(order, now)
        order.urgency_now = order.urgency(now)
    upcoming = [o for o in orders if o.is_upcoming(now, window)]
    on_board = [o for o in orders if not o.is_upcoming(now, window)]
    columns = [
        {"status": status, "title": title, "orders": [o for o in on_board if o.status == status]}
        for status, title in BOARD_COLUMNS
    ]
    return {
        "columns": columns,
        "upcoming": upcoming,
        "upcoming_window": window_minutes,
        "find": find,
        "found_count": len(orders),
        "board_error": error,
    }


@role_required(*STAFF_ROLES)
@require_GET
def staff_board(request):
    """Staff live board: Placed, Preparing, and Ready columns. HTMX polls get only the columns partial."""
    context = _board_context(request.GET.get("find"))
    partial = request.htmx and not request.htmx.history_restore_request
    response = render(request, "orders/_board_columns.html" if partial else "orders/staff_board.html", context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@role_required(*STAFF_ROLES)
@require_POST
def staff_order_advance(request, pk):
    """The one-tap button: move an order to its next status. Returns the refreshed board columns."""
    order = get_object_or_404(Order.objects, pk=pk)
    error = None
    try:
        order.advance(by=request.user)
    except ValidationError as e:
        error = _error_text(e)  # a coworker moved it first, or it's finished
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:staff_board")
    response = render(request, "orders/_board_columns.html", _board_context(request.POST.get("find"), error))
    return trigger_client_event(response, BOARD_CHANGED)


# --- Staff order history -------------------------------------------------------------------------

STAFF_ORDERS_PAGE_SIZE = 20


@role_required(*STAFF_ROLES)
@require_GET
def staff_orders_list(request):
    """Staff order history: search, filters, sort, and pages. HTMX requests get only the results partial."""
    form = StaffOrderFilterForm(request.GET)
    filters = form.filters()
    page_obj = Paginator(staff_orders(**filters), STAFF_ORDERS_PAGE_SIZE).get_page(request.GET.get("page"))
    context = {
        "form": form,
        "filters": filters,
        "page_obj": page_obj,
        "filtered": any(filters[name] for name in ("find", "status", "order_type", "day")),
    }
    partial = request.htmx and not request.htmx.history_restore_request
    response = render(request, "orders/_staff_order_results.html" if partial else "orders/staff_orders.html", context)
    patch_vary_headers(response, ["HX-Request"])
    return response


def _staff_detail_context(order, cancel_error=None, reason="", on_history=False):
    return {
        "order": order,
        "on_history": on_history,
        "lines": order.items.select_related("item_size__item", "item_size__size", "reward_item").prefetch_related(
            "add_ins__add_in"
        ),
        "payments": order.payments.select_related("gift_card"),
        "timeline": order.status_changes.select_related("changed_by"),
        "pickup_label": pickup_label(order.pickup_time, local_now()) if order.pickup_time else None,
        "hand_back": order.money_to_hand_back() if order.status == Order.Status.CANCELLED else [],
        "cancel_error": cancel_error,
        "reason": reason,
    }


def _render_staff_detail(request, order, **kwargs):
    template = "orders/_drawer.html" if request.htmx else "orders/staff_order_detail.html"
    # The drawer opened from the history page swaps differently (there are no board columns to update).
    on_history = request.GET.get("from") == "history" or request.POST.get("from") == "history"
    return render(request, template, _staff_detail_context(order, on_history=on_history, **kwargs))


@role_required(*STAFF_ROLES)
@require_GET
def staff_order_detail(request, pk):
    """An order's details: items, add-ins, payments, and status timeline. HTMX gets the drawer."""
    order = get_object_or_404(Order.objects.select_related("rewards_account"), pk=pk)
    return _render_staff_detail(request, order)


@role_required(*STAFF_ROLES)
@require_POST
def staff_order_cancel(request, pk):
    """Cancel an order with a reason, refunding everything. HTMX gets the refreshed drawer and the board reloads."""
    order = get_object_or_404(Order.objects, pk=pk)
    reason = request.POST.get("reason", "")
    try:
        order = cancel_order(order.pk, by=request.user, reason=reason)
    except ValidationError as e:
        if not request.htmx:
            messages.error(request, _error_text(e))
            return redirect("orders:staff_order_detail", pk=order.pk)
        return _render_staff_detail(request, order, cancel_error=_error_text(e), reason=reason)
    if not request.htmx:
        messages.success(request, f"Order #{order.pk} was cancelled.")
        return redirect("orders:staff_order_detail", pk=order.pk)
    order = Order.objects.select_related("rewards_account").get(pk=order.pk)
    return trigger_client_event(_render_staff_detail(request, order), ORDER_CANCELLED)
