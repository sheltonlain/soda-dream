from datetime import datetime, timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.dateformat import format as date_format
from django.views.decorators.http import require_GET, require_POST
from django_htmx.http import reswap, retarget, trigger_client_event

from accounts.permissions import CUSTOMER_ROLES, STAFF_ROLES, role_required

from .forms import CartLineForm
from .models import Order, OrderItem, StoreSettings
from .slots import available_slots, is_open_now, local_now, next_opening

VISIBLE_SLOTS = 16  # four rows of four per day; "Show more times" reveals the rest

# Sent with every response that changes the cart or a checkout choice; the checkout summary reloads on it.
CHECKOUT_CHANGED = "checkout-changed"


@role_required(*STAFF_ROLES)
def staff_board(request):
    """Staff live board. Placeholder until Phase 10."""
    return render(request, "orders/staff_board.html")


def _on_checkout_page(request):
    """True when an HTMX cart change comes from the checkout page, which shows the cart without its footer."""
    current = request.htmx.current_url_abs_path if request.htmx else None
    return bool(current) and current.startswith(reverse("orders:checkout"))


def _cart_context(user, error=None, on_checkout=False):
    cart = Order.existing_cart(user)
    lines = (
        cart.items.select_related("item_size__item__category", "item_size__size").prefetch_related(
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
        "on_checkout": on_checkout,
    }


def _render_cart(request, error=None):
    """The cart partial for HTMX requests, else back to the full cart page."""
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:cart")
    response = render(request, "orders/_cart.html", _cart_context(request.user, error, _on_checkout_page(request)))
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


@role_required(*CUSTOMER_ROLES)
def cart(request):
    partial = request.htmx and not request.htmx.history_restore_request
    response = render(request, "orders/_cart.html" if partial else "orders/cart.html", _cart_context(request.user))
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
                line.change(form.cleaned_data["size"], form.cleaned_data["quantity"], form.add_ins())
            except ValidationError as e:
                form.add_error(None, e)
            else:
                return _render_cart(request)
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


def _summary_context(user, cart, slots, now):
    settings_row = StoreSettings.load()
    totals = cart.calculate_totals(settings_row.tax_rate) if cart else None
    return {
        "totals": totals,
        "tax_percent": (settings_row.tax_rate * 100).normalize(),
        "blocker": cart.checkout_blocker(user, slots) if cart else "Your cart is empty.",
        "cart": cart,
        "pickup_label": pickup_label(cart.pickup_time, now) if cart and cart.pickup_time else None,
    }


@role_required(*CUSTOMER_ROLES)
@require_GET
def checkout(request):
    """One checkout page: pickup time, editable cart, rewards and gift card, totals, payment."""
    now = local_now()
    slots = available_slots(now)
    context = _cart_context(request.user, on_checkout=True)
    cart = context["cart"]
    context.update(_pickup_context(cart, slots, now))
    context.update(_summary_context(request.user, cart, slots, now))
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
