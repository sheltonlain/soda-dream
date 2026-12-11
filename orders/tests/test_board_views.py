from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.tests.factories import RewardsAccountFactory
from orders.models import Order, OrderStatusChange, StoreSettings
from orders.tests.factories import CartFactory, OrderFactory, OrderItemAddInFactory, OrderItemFactory
from payments.models import Payment

pytestmark = pytest.mark.django_db

BOARD = reverse("orders:staff_board")
HTMX = {"HTTP_HX_REQUEST": "true"}


def detail_url(order):
    return reverse("orders:staff_order_detail", args=[order.pk])


def advance_url(order):
    return reverse("orders:staff_order_advance", args=[order.pk])


def placed(employee, **kwargs):
    """A placed order with its placement recorded, as checkout leaves it."""
    order = OrderFactory(status=Order.Status.CART, **kwargs)
    order.change_status(Order.Status.PLACED, by=employee)
    return order


@pytest.mark.parametrize("who, expected", [("customer", 403), ("employee", 200), ("admin_user", 200)])
def test_board_drawer_and_advance_are_for_staff_only(client, request, employee, who, expected):
    order = placed(employee)
    client.force_login(request.getfixturevalue(who))

    assert client.get(BOARD).status_code == expected
    assert client.get(detail_url(order)).status_code == expected
    response = client.post(advance_url(order), **HTMX)
    assert response.status_code == expected
    assert Order.objects.get(pk=order.pk).status == (Order.Status.PLACED if expected == 403 else Order.Status.PREPARING)


def test_logged_out_staff_urls_redirect_to_login(client, employee):
    order = placed(employee)
    for url in (BOARD, detail_url(order)):
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith(reverse("accounts:login"))
    assert client.post(advance_url(order)).status_code == 302
    assert Order.objects.get(pk=order.pk).status == Order.Status.PLACED


def test_board_shows_each_active_order_in_its_column(client, employee):
    order = placed(employee, customer_name="Maya Lopez")
    preparing = OrderFactory(status=Order.Status.PREPARING, customer_name="Sam Lee")
    OrderFactory(status=Order.Status.PICKED_UP, customer_name="Gone Already")
    client.force_login(employee)

    response = client.get(BOARD)

    columns = {c["status"]: c["orders"] for c in response.context["columns"]}
    assert columns[Order.Status.PLACED] == [order]
    assert columns[Order.Status.PREPARING] == [preparing]
    assert columns[Order.Status.READY] == []
    content = response.content.decode()
    assert 'id="id_find"' in content and "Maya Lopez" in content and "Gone Already" not in content


def test_board_poll_returns_only_the_columns_partial(client, employee):
    placed(employee, customer_name="Maya Lopez")
    client.force_login(employee)

    response = client.get(BOARD, {"find": "maya"}, **HTMX)

    content = response.content.decode()
    assert "<html" not in content and 'id="id_find"' not in content  # Find box isn't replaced by a poll
    assert "Maya Lopez" in content
    assert "1 matching order for" in content
    assert "HX-Request" in response["Vary"]


def test_find_keeps_its_value_in_the_page_and_filters_cards(client, employee):
    placed(employee, customer_name="Maya Lopez")
    placed(employee, customer_name="Sam Lee", rewards_account=RewardsAccountFactory(phone="8065551234"))
    client.force_login(employee)

    response = client.get(BOARD, {"find": "555-1234"})

    content = response.content.decode()
    assert 'value="555-1234"' in content
    assert "Sam Lee" in content and "Maya Lopez" not in content


def test_new_badge_shows_only_on_recently_placed_orders(client, employee):
    fresh = placed(employee, customer_name="Fresh")
    older = placed(employee, customer_name="Older")
    older.status_changes.update(changed_at=timezone.now() - timedelta(minutes=5))
    client.force_login(employee)

    response = client.get(BOARD, **HTMX)

    cards = {o.customer_name: o.show_new for c in response.context["columns"] for o in c["orders"]}
    assert cards == {"Fresh": True, "Older": False}
    assert response.content.decode().count(">NEW<") == 1
    fresh.advance(by=employee)
    assert not Order.objects.get(pk=fresh.pk).is_new(timezone.now())  # Preparing orders aren't new


def test_advance_returns_the_refreshed_columns_and_keeps_find(client, employee):
    order = placed(employee, customer_name="Maya Lopez")
    placed(employee, customer_name="Sam Lee")
    client.force_login(employee)

    response = client.post(advance_url(order), {"find": "maya"}, **HTMX)

    assert response.status_code == 200
    assert "board-changed" in response["HX-Trigger"]  # an open drawer reloads itself
    columns = {c["status"]: c["orders"] for c in response.context["columns"]}
    assert columns[Order.Status.PREPARING] == [order]
    assert columns[Order.Status.PLACED] == []  # Sam is hidden by the Find filter
    change = order.status_changes.last()
    assert (change.from_status, change.to_status, change.changed_by) == ("placed", "preparing", employee)


def test_advancing_a_ready_order_to_picked_up_removes_its_card(client, employee):
    order = OrderFactory(status=Order.Status.READY, customer_name="Maya Lopez")
    client.force_login(employee)

    response = client.post(advance_url(order), **HTMX)

    assert Order.objects.get(pk=order.pk).status == Order.Status.PICKED_UP
    assert "Maya Lopez" not in response.content.decode()
    assert all(c["orders"] == [] for c in response.context["columns"])


def test_advancing_an_order_a_coworker_already_finished_shows_a_message(client, employee):
    order = OrderFactory(status=Order.Status.PICKED_UP)
    client.force_login(employee)

    response = client.post(advance_url(order), **HTMX)

    assert response.status_code == 200
    assert response.context["board_error"] == f"Order #{order.pk} is picked up and can't move on."
    assert not order.status_changes.exists()


def test_advance_needs_post_and_never_touches_carts(client, employee):
    order = placed(employee)
    cart = CartFactory()
    client.force_login(employee)

    assert client.get(advance_url(order)).status_code == 405
    assert client.post(advance_url(cart), **HTMX).status_code == 404
    assert client.get(detail_url(cart)).status_code == 404


def test_advance_without_htmx_redirects_back_to_the_board(client, employee):
    order = placed(employee)
    client.force_login(employee)

    response = client.post(advance_url(order))

    assert response.status_code == 302 and response.url == BOARD
    assert Order.objects.get(pk=order.pk).status == Order.Status.PREPARING


def test_drawer_shows_items_add_ins_payments_and_timeline(client, employee):
    account = RewardsAccountFactory(phone="8065551234")
    order = placed(employee, customer_name="Maya Lopez", rewards_account=account, total=Decimal("4.50"))
    line = OrderItemFactory(order=order, quantity=2)
    OrderItemAddInFactory(order_item=line, add_in__name="Vanilla", quantity=2)
    Payment.objects.create(order=order, method=Payment.Method.STRIPE_CARD, amount="4.50", card_last4="4242")
    order.advance(by=employee)
    client.force_login(employee)

    response = client.get(detail_url(order), **HTMX)

    content = response.content.decode()
    assert "<html" not in content and 'data-testid="drawer"' in content
    assert "Maya Lopez" in content and "(806) 555-1234" in content
    assert f"2× {line.item_size.item.name}" in content and "2× Vanilla" in content
    assert "••••4242" in content
    assert [(c.from_status, c.to_status) for c in response.context["timeline"]] == [
        ("cart", "placed"),
        ("placed", "preparing"),
    ]
    assert "Mark ready" in content  # the drawer's own advance button


def test_order_detail_without_htmx_is_a_full_page(client, employee):
    order = placed(employee, customer_name="Maya Lopez")
    client.force_login(employee)

    response = client.get(detail_url(order))

    content = response.content.decode()
    assert "<html" in content and "Maya Lopez" in content and 'data-testid="drawer"' not in content


def _board_names(response):
    columns = {c["status"]: [o.customer_name for o in c["orders"]] for c in response.context["columns"]}
    return columns, [o.customer_name for o in response.context["upcoming"]]


def test_placed_orders_beyond_the_upcoming_window_wait_in_the_upcoming_lane_until_it_comes_near(
    client, employee, clock
):
    StoreSettings.objects.create(upcoming_window_minutes=20)
    now = clock.now
    placed(employee, customer_name="Soon", pickup_time=now + timedelta(minutes=20))
    placed(employee, customer_name="Later", pickup_time=now + timedelta(minutes=21))
    placed(employee, customer_name="Tomorrow", pickup_time=now + timedelta(days=1))
    OrderFactory(status=Order.Status.PREPARING, customer_name="Early start", pickup_time=now + timedelta(hours=2))
    client.force_login(employee)

    columns, upcoming = _board_names(client.get(BOARD))
    assert columns["placed"] == ["Soon"]
    assert columns["preparing"] == ["Early start"]  # only Placed orders wait in Upcoming
    assert upcoming == ["Later", "Tomorrow"]

    clock.now = now + timedelta(minutes=1)  # Later is now 20 minutes out
    columns, upcoming = _board_names(client.get(BOARD, **HTMX))
    assert columns["placed"] == ["Soon", "Later"]
    assert upcoming == ["Tomorrow"]


def test_ready_cards_count_waiting_time_from_when_the_order_became_ready(client, employee, clock):
    def ready(name, placed_ago, ready_ago):
        order = placed(employee, customer_name=name, pickup_time=clock.now + timedelta(minutes=5))
        order.advance(by=employee)
        order.advance(by=employee)
        stamps = [placed_ago, placed_ago - 5, ready_ago]  # placed, preparing, ready (minutes ago)
        for change, ago in zip(order.status_changes.order_by("pk"), stamps, strict=True):
            OrderStatusChange.objects.filter(pk=change.pk).update(changed_at=clock.now - timedelta(minutes=ago))
        return order

    fresh = ready("Fresh", placed_ago=20, ready_ago=3)
    stale = ready("Stale", placed_ago=30, ready_ago=12)
    client.force_login(employee)

    html = client.get(BOARD, **HTMX).content.decode()
    fresh_card = html.split(f'id="order-{fresh.pk}"')[1].split("</article>")[0]
    stale_card = html.split(f'id="order-{stale.pk}"')[1].split("</article>")[0]
    assert "waiting 3 min" in fresh_card
    assert 'data-urgency="normal"' in fresh_card
    assert "waiting 12 min" in stale_card
    assert 'data-urgency="red"' in stale_card


def test_upcoming_lane_is_collapsed_unless_find_matches_an_order_in_it(client, employee, clock):
    placed(employee, customer_name="Tomorrow Tess", pickup_time=clock.now + timedelta(days=1))
    placed(employee, customer_name="Soon Sam", pickup_time=clock.now + timedelta(minutes=10))
    client.force_login(employee)

    def lane(response):
        html = response.content.decode()
        return html.split('data-testid="upcoming-lane"')[1].split("</details>")[0]

    collapsed = lane(client.get(BOARD))
    assert "Tomorrow Tess" in collapsed
    assert "Tomorrow" in collapsed.split("Tomorrow Tess")[0]  # tomorrow's orders show their day
    assert "open" not in collapsed.split(">")[0]
    assert "open" in lane(client.get(BOARD, {"find": "tess"}, **HTMX)).split(">")[0]
    assert "open" not in lane(client.get(BOARD, {"find": "sam"}, **HTMX)).split(">")[0]


# --- Cancel ---------------------------------------------------------------------------------------


def cancel_url(order):
    return reverse("orders:staff_order_cancel", args=[order.pk])


def cash_order(employee, amount="4.33"):
    """A walk-in paid in cash, now preparing."""
    order = OrderFactory(status=Order.Status.CART, order_type=Order.Type.IN_STORE, customer_name="Casey")
    order.change_status(Order.Status.PREPARING, by=employee)
    Payment.objects.create(order=order, method=Payment.Method.CASH, amount=Decimal(amount))
    return order


@pytest.mark.parametrize("who, expected", [("customer", 403), ("employee", 200), ("admin_user", 200)])
def test_cancel_is_for_staff_only(client, request, employee, who, expected):
    order = placed(employee)
    client.force_login(request.getfixturevalue(who))

    response = client.post(cancel_url(order), {"reason": "Out of ice"}, **HTMX)

    assert response.status_code == expected
    status = Order.objects.get(pk=order.pk).status
    assert status == (Order.Status.PLACED if expected == 403 else Order.Status.CANCELLED)


def test_cancel_logged_out_redirects_and_get_is_refused(client, employee):
    order = placed(employee)
    response = client.post(cancel_url(order), {"reason": "Out of ice"})
    assert response.status_code == 302 and response.url.startswith(reverse("accounts:login"))

    client.force_login(employee)
    assert client.get(cancel_url(order)).status_code == 405
    assert client.post(cancel_url(CartFactory()), {"reason": "x"}).status_code == 404  # carts aren't orders
    assert Order.objects.get(pk=order.pk).status == Order.Status.PLACED


def test_drawer_hides_cancel_behind_a_reason_form(client, employee):
    order = placed(employee)
    client.force_login(employee)

    content = client.get(detail_url(order), **HTMX).content.decode()

    assert 'data-testid="cancel-form"' in content
    assert 'name="reason"' in content and "required" in content
    assert "<details" in content  # collapsed, away from the advance button
    assert "autofocus" not in content  # opening the drawer doesn't jump to the cancel form


def test_cancel_without_a_reason_shows_an_error_and_changes_nothing(client, employee):
    order = cash_order(employee)
    client.force_login(employee)

    response = client.post(cancel_url(order), {"reason": "  "}, **HTMX)

    assert response.status_code == 200
    content = response.content.decode()
    assert "Enter a reason for cancelling." in content
    assert "autofocus" in content and '<details class="mt-6 border-t border-base-200 pt-3" open>' in content
    assert Order.objects.get(pk=order.pk).status == Order.Status.PREPARING
    assert not order.payments.filter(amount__lt=0).exists()


def test_cancel_returns_the_drawer_with_the_cash_to_hand_back_and_refreshes_the_board(client, employee):
    order = cash_order(employee)
    client.force_login(employee)

    response = client.post(cancel_url(order), {"reason": "Wrong drink"}, **HTMX)

    content = response.content.decode()
    assert 'data-testid="drawer"' in content
    assert 'data-testid="hand-back"' in content and "Cash" in content and "$4.33" in content
    assert "Wrong drink" in content  # the reason on the timeline
    assert 'data-testid="cancel-form"' not in content  # can't cancel twice
    assert "order-cancelled" in response.headers["HX-Trigger"]  # the board's columns reload
    assert Order.objects.get(pk=order.pk).status == Order.Status.CANCELLED


def test_a_refused_card_refund_shows_why_in_the_drawer(client, employee, fake_gateway):
    order = placed(employee)
    Payment.objects.create(order=order, method=Payment.Method.STRIPE_CARD, amount="4.50", processor_id="pi_x")
    fake_gateway.refund_status = "failed"
    client.force_login(employee)

    response = client.post(cancel_url(order), {"reason": "Out of ice"}, **HTMX)

    assert "wasn&#x27;t cancelled" in response.content.decode()
    assert Order.objects.get(pk=order.pk).status == Order.Status.PLACED


def test_cancel_without_htmx_redirects_to_the_order_page(client, employee):
    order = cash_order(employee)
    client.force_login(employee)

    response = client.post(cancel_url(order), {"reason": "Wrong drink"})

    assert response.status_code == 302 and response.url == detail_url(order)
    assert Order.objects.get(pk=order.pk).status == Order.Status.CANCELLED
