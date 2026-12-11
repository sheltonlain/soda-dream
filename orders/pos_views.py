"""The staff point of sale: item buttons on the left, the employee's live ticket (a draft Order) on the right.

The ticket is an in-store cart, one per employee. Lines use the same pricing and validation as online carts;
Send runs create_in_store_order, which redeems the gift card, records cash or terminal payment for the rest,
spends reward points, and puts the order on the board.

The customer panel links a rewards account by phone; rewards and the gift card live on the ticket.
"""

from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_GET, require_POST
from django_htmx.http import HttpResponseClientRedirect, retarget, trigger_client_event

from accounts.permissions import STAFF_ROLES, role_required
from accounts.services import create_rewards_account, find_rewards_account
from menu.models import MenuItem, RewardItem
from menu.queries import POS_POPULAR, pos_items, pos_tabs
from payments.models import GiftCard, Payment

from .forms import PosLineForm
from .models import Order, OrderItem
from .services import create_in_store_order

PICKER_CLOSED = "pos-picker-closed"  # the page empties the picker modal on this event
TICKET_STALE = "pos-ticket-stale"  # the ticket reloads on this event (a rewards account was linked or removed)


def _error_text(e):
    return " ".join(e.messages)


def _ticket_context(draft, error=None):
    """The ticket: lines (each with the rewards it can take), totals, and what the gift card leaves to pay."""
    lines = list(
        draft.items.select_related("item_size__item", "item_size__size", "reward_item").prefetch_related(
            "add_ins__add_in"
        )
    )
    account = draft.rewards_account
    options = {row["line"].pk: row["options"] for row in draft.reward_lines(account)} if account else {}
    for line in lines:
        line.reward_options = options.get(line.pk, [])
    totals = draft.calculate_totals()
    card = draft.gift_card
    gift_amount = min(card.balance, totals.total) if card and card.is_active else Decimal("0.00")
    return {
        "draft": draft,
        "lines": lines,
        "totals": totals,
        "account": account,
        "gift_card": card,
        "gift_amount": gift_amount,
        "amount_due": totals.total - gift_amount,
        "ticket_error": error,
    }


def _render_ticket(request, draft, error=None):
    return render(request, "orders/_pos_ticket.html", _ticket_context(draft, error))


def _items_context(request):
    q = (request.GET.get("q") or "").strip()[:100]
    tabs = pos_tabs()
    tab = request.GET.get("tab") or POS_POPULAR
    if tab not in {key for key, _name in tabs}:
        tab = POS_POPULAR
    return {"tabs": tabs, "tab": tab, "q": q, "items": pos_items(tab=tab, q=q)}


def _draft_line(request, pk):
    """A line on the employee's own POS ticket; anything else is a 404."""
    return get_object_or_404(
        OrderItem.objects.select_related("order", "item_size__item__category", "item_size__size"),
        pk=pk,
        order__placed_by=request.user,
        order__status=Order.Status.CART,
        order__order_type=Order.Type.IN_STORE,
    )


def _ticket_changed(request, draft, error=None):
    """After a change to the ticket: HTMX gets the ticket partial (and the picker closes); others go back."""
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:pos")
    response = retarget(_render_ticket(request, draft, error), "#pos-ticket")
    # After the swap: closing the picker first would remove the form that sent the request, and htmx
    # skips the swap for a request whose element has left the page.
    return trigger_client_event(response, PICKER_CLOSED, after="settle")


@role_required(*STAFF_ROLES)
@require_GET
def pos(request):
    """The POS screen. HTMX requests (tab or search) get only the item buttons."""
    if request.htmx and not request.htmx.history_restore_request:
        response = render(request, "orders/_pos_items.html", _items_context(request))
    else:
        draft = Order.pos_draft_for(request.user)
        context = {**_items_context(request), **_ticket_context(draft), **_customer_context(draft)}
        response = render(request, "orders/pos.html", context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@role_required(*STAFF_ROLES)
@require_POST
def pos_quick_add(request, pk):
    """Food goes straight onto the ticket: one of the item, in its only size."""
    item = get_object_or_404(MenuItem, pk=pk, is_active=True, category__is_active=True)
    draft = Order.pos_draft_for(request.user)
    item_size = item.item_sizes.filter(size__is_active=True).first()
    error = None
    try:
        if item_size is None:
            raise ValidationError(f"{item.name} has no size to order.")
        if item.needs_picker:
            raise ValidationError(f"Pick a size and add-ins for {item.name}.")
        draft.add_item(item_size, 1)
    except ValidationError as e:
        error = _error_text(e)
    return _ticket_changed(request, draft, error)


def _render_picker(request, form, item, line=None, status=200):
    context = {"form": form, "item": item, "line": line}
    template = "orders/_pos_picker.html" if request.htmx else "orders/pos_picker.html"
    return render(request, template, context, status=status)


@role_required(*STAFF_ROLES)
def pos_item(request, pk):
    """The size and add-in picker for a drink. GET shows it; POST adds the line to the ticket."""
    item = get_object_or_404(
        MenuItem.objects.select_related("category"), pk=pk, is_active=True, category__is_active=True
    )
    if request.method != "POST":
        return _render_picker(request, PosLineForm(item), item)
    form = PosLineForm(item, request.POST)
    if form.is_valid():
        draft = Order.pos_draft_for(request.user)
        try:
            draft.add_item(
                form.cleaned_data["size"], form.cleaned_data["quantity"], form.add_ins(), form.cleaned_data["note"]
            )
        except ValidationError as e:
            form.add_error(None, e)
        else:
            return _ticket_changed(request, draft)
    return _render_picker(request, form, item)


@role_required(*STAFF_ROLES)
def pos_line_edit(request, pk):
    """Tap a ticket line to change its size, quantity, add-ins, or note."""
    line = _draft_line(request, pk)
    item = line.item_size.item
    if request.method != "POST":
        initial = {"size": line.item_size.pk, "quantity": line.quantity, "note": line.note}
        return _render_picker(request, PosLineForm(item, initial=initial, add_ins=line.add_in_quantities()), item, line)
    form = PosLineForm(item, request.POST)
    if form.is_valid():
        try:
            line.change(
                form.cleaned_data["size"], form.cleaned_data["quantity"], form.add_ins(), form.cleaned_data["note"]
            )
        except ValidationError as e:
            form.add_error(None, e)
        else:
            return _ticket_changed(request, line.order)
    return _render_picker(request, form, item, line)


@role_required(*STAFF_ROLES)
def pos_line_note(request, pk):
    """Add or change the note on any ticket line, food included, without opening the size and add-in picker."""
    line = _draft_line(request, pk)
    template = "orders/_pos_note.html" if request.htmx else "orders/pos_note.html"
    if request.method != "POST":
        return render(request, template, {"line": line, "note": line.note})
    note = request.POST.get("note", "")
    try:
        line.set_note(note)
    except ValidationError as e:
        return render(request, template, {"line": line, "note": note, "error": _error_text(e)})
    return _ticket_changed(request, line.order)


@role_required(*STAFF_ROLES)
@require_POST
def pos_line_quantity(request, pk):
    """The − / + buttons on a ticket line."""
    line = _draft_line(request, pk)
    error = None
    try:
        line.set_quantity(line.quantity + (1 if request.POST.get("step") == "up" else -1))
    except ValidationError as e:
        error = _error_text(e)
    return _ticket_changed(request, line.order, error)


@role_required(*STAFF_ROLES)
@require_POST
def pos_line_remove(request, pk):
    line = _draft_line(request, pk)
    draft = line.order
    line.delete()
    return _ticket_changed(request, draft)


@role_required(*STAFF_ROLES)
@require_POST
def pos_name(request):
    """Save the name for the order as it's typed, so it survives a reload."""
    draft = Order.pos_draft_for(request.user)
    try:
        draft.set_customer_name(request.POST.get("customer_name"))
    except ValidationError as e:
        return HttpResponse(_error_text(e), status=422)
    return HttpResponse(status=204)


@role_required(*STAFF_ROLES)
@require_POST
def pos_clear(request):
    """Start the ticket over: remove every line, the name, the rewards account, and the gift card.
    The page asks to confirm first."""
    draft = Order.pos_draft_for(request.user)
    draft.items.all().delete()
    draft.set_customer_name("")
    draft.set_rewards_account(None, by=request.user)
    draft.set_ticket_gift_card(None, by=request.user)
    return redirect("orders:pos")


@role_required(*STAFF_ROLES)
@require_GET
def pos_ticket(request):
    """The ticket partial alone; the page reloads it after the rewards account changes."""
    return _render_ticket(request, Order.pos_draft_for(request.user))


# --- Rewards account: look up by phone, create, remove ---


def _customer_context(draft, error=None, not_found="", name_prefilled=False):
    return {
        "draft": draft,
        "account": draft.rewards_account,
        "customer_error": error,
        "not_found": not_found,
        "name_prefilled": name_prefilled,
    }


def _customer_changed(request, draft, error=None, not_found="", name_prefilled=False):
    """After a rewards lookup: HTMX gets the customer panel (and the ticket reloads); others go back."""
    if not request.htmx:
        if error:
            messages.error(request, error)
        elif not_found:
            messages.info(request, f"No rewards account for {not_found}.")
        return redirect("orders:pos")
    context = _customer_context(draft, error, not_found, name_prefilled)
    response = render(request, "orders/_pos_customer.html", context)
    return trigger_client_event(response, TICKET_STALE) if error is None and not not_found else response


def _sync_ticket_name(draft, old_name, new_name):
    """Keep the ticket's name in step with the account's when it was the account's name (or blank).

    Returns True when it changed, so the name field is sent out-of-band. A name staff typed themselves is kept.
    """
    if draft.customer_name not in ("", old_name) or draft.customer_name == new_name:
        return False
    draft.set_customer_name(new_name)
    return True


def _link_account(request, draft, account):
    """Link `account` to the ticket and, if the ticket has no name yet, fill it in from the account."""
    draft.set_rewards_account(account, by=request.user)
    prefill = bool(account.display_name) and _sync_ticket_name(draft, "", account.display_name)
    return _customer_changed(request, draft, name_prefilled=prefill)


@role_required(*STAFF_ROLES)
@require_POST
def pos_rewards_lookup(request):
    """Find the customer's rewards account by phone and link it to the ticket, or offer to create one."""
    draft = Order.pos_draft_for(request.user)
    phone = request.POST.get("phone", "")
    try:
        account = find_rewards_account(phone, by=request.user)
    except ValidationError as e:
        return _customer_changed(request, draft, _error_text(e))
    if account is None:
        return _customer_changed(request, draft, not_found=phone.strip())
    return _link_account(request, draft, account)


@role_required(*STAFF_ROLES)
@require_POST
def pos_rewards_create(request):
    """Create a rewards account with the phone number (and the name, if given) and link it to the ticket."""
    draft = Order.pos_draft_for(request.user)
    try:
        account = create_rewards_account(
            request.POST.get("phone", ""), by=request.user, name=request.POST.get("name", "")
        )
    except ValidationError as e:
        return _customer_changed(request, draft, _error_text(e))
    return _link_account(request, draft, account)


@role_required(*STAFF_ROLES)
@require_POST
def pos_rewards_name(request):
    """Save or correct the linked walk-in account's name."""
    draft = Order.pos_draft_for(request.user)
    if draft.rewards_account is None:
        return _customer_changed(request, draft, "Look up the customer's rewards account first.")
    account = draft.rewards_account
    old_name = account.display_name
    try:
        account.set_name(request.POST.get("name", ""), by=request.user)
    except ValidationError as e:
        return _customer_changed(request, draft, _error_text(e))
    renamed = _sync_ticket_name(draft, old_name, account.display_name)
    return _customer_changed(request, draft, name_prefilled=renamed)


@role_required(*STAFF_ROLES)
@require_POST
def pos_rewards_unlink(request):
    """Take the rewards account off the ticket (and any rewards it was paying for), and its name if the ticket
    still shows it."""
    draft = Order.pos_draft_for(request.user)
    old_name = draft.rewards_account.display_name if draft.rewards_account else ""
    draft.set_rewards_account(None, by=request.user)
    cleared = bool(old_name) and _sync_ticket_name(draft, old_name, "")
    return _customer_changed(request, draft, name_prefilled=cleared)


@role_required(*STAFF_ROLES)
@require_POST
def pos_line_reward(request, pk):
    """Redeem the linked account's reward on one item of a ticket line. Points are spent on Send."""
    line = _draft_line(request, pk)
    reward = RewardItem.objects.active().filter(pk=request.POST.get("reward") or 0).first()
    error = None
    try:
        if reward is None:
            raise ValidationError("That reward isn't available anymore.")
        if line.order.rewards_account is None:
            raise ValidationError("Look up the customer's rewards account first.")
        line.apply_reward(reward, line.order.rewards_account, request.user)
    except ValidationError as e:
        error = _error_text(e)
    return _ticket_changed(request, line.order, error)


@role_required(*STAFF_ROLES)
@require_POST
def pos_line_reward_remove(request, pk):
    line = _draft_line(request, pk)
    line.remove_reward()
    return _ticket_changed(request, line.order)


# --- Gift card by code ---


@role_required(*STAFF_ROLES)
@require_POST
def pos_gift_card(request):
    """Put a gift card on the ticket by its code. Claimed or not, it works at the counter; redeemed on Send."""
    draft = Order.pos_draft_for(request.user)
    error = None
    try:
        draft.set_ticket_gift_card(GiftCard.find(request.POST.get("code", "")), by=request.user)
    except ValidationError as e:
        error = _error_text(e)
    return _ticket_changed(request, draft, error)


@role_required(*STAFF_ROLES)
@require_POST
def pos_gift_card_remove(request):
    draft = Order.pos_draft_for(request.user)
    draft.set_ticket_gift_card(None, by=request.user)
    return _ticket_changed(request, draft)


def _cash_received(value):
    try:
        return Decimal((value or "").strip().lstrip("$"))
    except InvalidOperation:
        return None


@role_required(*STAFF_ROLES)
@require_POST
def pos_send(request):
    """Send the ticket to the board as Preparing, with its payment. Opens the completion screen."""
    draft = Order.existing_cart(request.user)
    method = request.POST.get("method")
    try:
        if draft is None or draft.order_type != Order.Type.IN_STORE:
            raise ValidationError("Add an item to the ticket first.")
        draft.set_customer_name(request.POST.get("customer_name"))
        cash = _cash_received(request.POST.get("cash_received")) if method == Payment.Method.CASH else None
        sale = create_in_store_order(draft.pk, by=request.user, method=method, cash_received=cash)
    except ValidationError as e:
        if not request.htmx:
            messages.error(request, _error_text(e))
            return redirect("orders:pos")
        return render(request, "orders/_pos_send_error.html", {"error": _error_text(e)})
    done_url = reverse("orders:pos_done", args=[sale.order.pk])
    if method == Payment.Method.CASH:
        done_url += f"?change={sale.change_due}"
    return HttpResponseClientRedirect(done_url) if request.htmx else redirect(done_url)


@role_required(*STAFF_ROLES)
@require_GET
def pos_done(request, pk):
    """The big completion screen: who it's for and the change to hand back."""
    order = get_object_or_404(Order.objects.select_related("rewards_account"), pk=pk, order_type=Order.Type.IN_STORE)
    change = _cash_received(request.GET.get("change"))
    context = {
        "order": order,
        "change": change if change is not None and change >= 0 else None,
        "payments": order.payments.filter(amount__gt=0).select_related("gift_card"),
        "points_redeemed": -sum(order.points_transactions.values_list("points", flat=True)),
    }
    return render(request, "orders/pos_done.html", context)
