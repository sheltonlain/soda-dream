"""Query functions for staff order screens."""

import re
from datetime import datetime, time, timedelta

from django.db.models import Max, Min, Q
from django.db.models.functions import Coalesce, Lower
from django.utils import timezone

from .models import Order

BOARD_STATUSES = (Order.Status.PLACED, Order.Status.PREPARING, Order.Status.READY)
MIN_PHONE_DIGITS = 4  # shorter numbers are order numbers, not phone fragments


def find_filter(find):
    """Q for the Find box: name, phone (however it's typed), or order number ('#12' means order number only)."""
    find = (find or "").strip()
    digits = re.sub(r"\D", "", find)
    if find.startswith("#"):
        return Q(pk=int(digits)) if digits else Q(pk__in=[])
    query = Q(customer_name__icontains=find)
    if digits:
        query |= Q(pk=int(digits))
        if len(digits) >= MIN_PHONE_DIGITS:
            query |= Q(rewards_account__phone__contains=digits)
    return query


def board_orders(find=""):
    """Placed, preparing, and ready orders for the staff board, soonest first, optionally narrowed by Find.

    Online orders sort by pickup time; walk-ins (no pickup time) by when they were rung up.
    """
    orders = (
        Order.objects.filter(status__in=BOARD_STATUSES)
        .select_related("rewards_account")
        .annotate(
            status_changed_at=Max("status_changes__changed_at"),  # for Order.status_since()
            board_entered_at=Min("status_changes__changed_at"),  # for Order.entered_board_at()
        )
        .prefetch_related("items__item_size__item", "items__item_size__size", "items__add_ins__add_in")
        .order_by(Coalesce("pickup_time", "created_at"), "pk")
    )
    if find and find.strip():
        orders = orders.filter(find_filter(find))
    return orders


# Statuses a customer can filter their orders by. Anything else (including "cart") is ignored.
CUSTOMER_STATUS_FILTERS = (
    Order.Status.PLACED,
    Order.Status.PREPARING,
    Order.Status.READY,
    Order.Status.PICKED_UP,
    Order.Status.CANCELLED,
)


def customer_orders(user, status=""):
    """A customer's own orders, newest first, optionally narrowed to one status."""
    orders = Order.objects.visible_to(user).order_by("-created_at", "-pk")
    if status in CUSTOMER_STATUS_FILTERS:
        orders = orders.filter(status=status)
    return orders


# Statuses and types staff can filter the order history by. Anything else (including "cart") is ignored.
STAFF_STATUS_FILTERS = CUSTOMER_STATUS_FILTERS
STAFF_TYPE_FILTERS = (Order.Type.ONLINE, Order.Type.IN_STORE)

# Whitelist: URL sort value -> (label, ORM ordering). Anything else falls back to STAFF_DEFAULT_SORT.
STAFF_SORTS = {
    "newest": ("Newest first", ["-created_at", "-pk"]),
    "oldest": ("Oldest first", ["created_at", "pk"]),
    "due": ("Pickup time", ["for_time", "pk"]),
    "-total": ("Total: high to low", ["-total", "-pk"]),
    "total": ("Total: low to high", ["total", "-pk"]),
    "name": ("Customer name", [Lower("customer_name"), "-pk"]),
}
STAFF_DEFAULT_SORT = "newest"


def _local_midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def staff_orders(find="", status="", order_type="", day=None, sort=""):
    """Placed orders (never carts) for the staff order history, filtered, searched, and sorted.

    `day` matches the day an order is for: its pickup time, or when it was rung up for walk-ins.
    """
    orders = Order.objects.select_related("rewards_account").annotate(for_time=Coalesce("pickup_time", "created_at"))
    if status in STAFF_STATUS_FILTERS:
        orders = orders.filter(status=status)
    if order_type in STAFF_TYPE_FILTERS:
        orders = orders.filter(order_type=order_type)
    if day is not None:
        orders = orders.filter(
            for_time__gte=_local_midnight(day), for_time__lt=_local_midnight(day + timedelta(days=1))
        )
    if find and find.strip():
        orders = orders.filter(find_filter(find))
    _label, ordering = STAFF_SORTS.get(sort, STAFF_SORTS[STAFF_DEFAULT_SORT])
    return orders.order_by(*ordering)
