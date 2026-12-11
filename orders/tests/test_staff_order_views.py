import re
from datetime import date

import pytest
from django.urls import reverse

from orders.models import Order
from orders.tests.factories import CartFactory, OrderFactory

pytestmark = pytest.mark.django_db

HISTORY = reverse("orders:staff_orders")
HTMX = {"HTTP_HX_REQUEST": "true"}


def test_logged_out_users_are_sent_to_login(client):
    response = client.get(HISTORY)

    assert response.status_code == 302
    assert reverse("accounts:login") in response.url


@pytest.mark.parametrize("who, expected", [("customer", 403), ("employee", 200), ("admin_user", 200)])
def test_order_history_is_for_staff_only(client, request, who, expected):
    client.force_login(request.getfixturevalue(who))

    assert client.get(HISTORY).status_code == expected


def test_full_page_and_htmx_partial(client, employee):
    order = OrderFactory(customer_name="Maya")
    CartFactory(customer_name="Maya cart")
    client.force_login(employee)

    page = client.get(HISTORY)
    partial = client.get(HISTORY, **HTMX)

    assert page.templates[0].name == "orders/staff_orders.html"
    assert b'id="order-filters"' in page.content
    assert [t.name for t in partial.templates] == ["orders/_staff_order_results.html"]
    assert b"order-filters" not in partial.content
    assert partial.content.count(b'data-testid="staff-order-row"') == 1  # the cart never shows
    assert f"#{order.pk}".encode() in partial.content
    assert "HX-Request" in page["Vary"]


def test_url_params_rebuild_filters_and_bad_values_are_ignored(client, employee):
    maya = OrderFactory(customer_name="Maya", status=Order.Status.CANCELLED)
    OrderFactory(customer_name="Sam")
    client.force_login(employee)

    response = client.get(HISTORY, {"find": "maya", "status": "cancelled", "type": "online", "sort": "oldest"})
    filters = response.context["filters"]

    assert filters == {"find": "maya", "status": "cancelled", "order_type": "online", "day": None, "sort": "oldest"}
    assert [o.pk for o in response.context["page_obj"]] == [maya.pk]
    assert b'value="maya"' in response.content  # the search box is refilled after refresh or Back

    bad = client.get(HISTORY, {"status": "cart", "type": "drone", "day": "not-a-date", "sort": "pk", "page": "99"})
    assert bad.status_code == 200
    assert bad.context["filters"] == {"find": "", "status": "", "order_type": "", "day": None, "sort": "newest"}


def test_day_param_and_pages(client, employee):
    for _ in range(21):
        OrderFactory()
    client.force_login(employee)

    first = client.get(HISTORY)
    second = client.get(HISTORY, {"page": 2}, **HTMX)
    other_day = client.get(HISTORY, {"day": "2020-01-01"})

    assert len(first.context["page_obj"]) == 20
    assert len(second.context["page_obj"]) == 1
    assert other_day.context["filters"]["day"] == date(2020, 1, 1)
    assert b'data-testid="no-orders"' in other_day.content


def test_rows_open_the_drawer_in_history_mode(client, employee):
    order = OrderFactory(status=Order.Status.PLACED)
    client.force_login(employee)
    detail = reverse("orders:staff_order_detail", args=[order.pk])

    rows = client.get(HISTORY, **HTMX)
    drawer = client.get(detail, {"from": "history"}, **HTMX)

    assert f'hx-get="{detail}?from=history"'.encode() in rows.content
    assert drawer.context["on_history"] is True
    assert b'hx-swap="none"' in drawer.content  # advance doesn't target the board's columns
    assert b'name="from" value="history"' in drawer.content
    assert client.get(detail, **HTMX).context["on_history"] is False


def clear_button(response):
    return re.search(r'<button[^>]*id="clear-filters"[^>]*>', response.content.decode()).group()


def test_clear_button_is_enabled_only_when_a_filter_is_set(client, employee):
    client.force_login(employee)

    assert "disabled" in clear_button(client.get(HISTORY, {"sort": "oldest"}))  # a sort alone isn't a filter
    for param in ({"find": "maya"}, {"status": "placed"}, {"type": "online"}, {"day": "2020-01-01"}):
        assert "disabled" not in clear_button(client.get(HISTORY, param))
