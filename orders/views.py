from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST
from django_htmx.http import reswap, retarget

from accounts.permissions import CUSTOMER_ROLES, STAFF_ROLES, role_required

from .forms import CartLineForm
from .models import Order, OrderItem


@role_required(*STAFF_ROLES)
def staff_board(request):
    """Staff live board. Placeholder until Phase 10."""
    return render(request, "orders/staff_board.html")


def _cart_context(user, error=None):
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
    }


def _render_cart(request, error=None):
    """The cart partial for HTMX requests, else back to the full cart page."""
    if not request.htmx:
        if error:
            messages.error(request, error)
        return redirect("orders:cart")
    return render(request, "orders/_cart.html", _cart_context(request.user, error))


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
