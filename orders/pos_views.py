"""The staff point of sale: item buttons on the left, the employee's live ticket (a draft Order) on the right.

The ticket is an in-store cart, one per employee. Lines use the same pricing and validation as online carts;
Send runs create_in_store_order, which records cash or terminal payment and puts the order on the board.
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
from menu.models import MenuItem
from menu.queries import POS_POPULAR, pos_items, pos_tabs
from payments.models import Payment

from .forms import PosLineForm
from .models import Order, OrderItem
from .services import create_in_store_order

PICKER_CLOSED = "pos-picker-closed"  # the page empties the picker modal on this event


def _error_text(e):
    return " ".join(e.messages)


def _ticket_context(draft, error=None):
    lines = draft.items.select_related("item_size__item", "item_size__size").prefetch_related("add_ins__add_in")
    return {"draft": draft, "lines": lines, "totals": draft.calculate_totals(), "ticket_error": error}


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
        response = render(request, "orders/pos.html", {**_items_context(request), **_ticket_context(draft)})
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
    """Start the ticket over: remove every line and the name. The page asks to confirm first."""
    draft = Order.pos_draft_for(request.user)
    draft.items.all().delete()
    draft.set_customer_name("")
    return redirect("orders:pos")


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
    order = get_object_or_404(Order.objects, pk=pk, order_type=Order.Type.IN_STORE)
    change = _cash_received(request.GET.get("change"))
    context = {
        "order": order,
        "change": change if change is not None and change >= 0 else None,
        "payments": order.payments.filter(amount__gt=0),
    }
    return render(request, "orders/pos_done.html", context)
