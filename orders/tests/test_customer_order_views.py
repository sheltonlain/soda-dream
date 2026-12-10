import pytest
from django.urls import reverse

from accounts.tests.factories import EmployeeFactory, VerifiedCustomerFactory
from orders.models import Order
from orders.tests.factories import CartFactory, OrderFactory

pytestmark = pytest.mark.django_db

POLL = 'hx-trigger="every 15s"'


def test_tracker_polls_while_the_order_is_active_and_stops_once_it_is_finished(client):
    maya = VerifiedCustomerFactory()
    client.force_login(maya)
    order = OrderFactory(placed_by=maya, rewards_account=maya.rewards_account)
    url = reverse("orders:order_tracker", args=[order.pk])

    for active in (Order.Status.PLACED, Order.Status.PREPARING, Order.Status.READY):
        Order.objects.filter(pk=order.pk).update(status=active)
        assert POLL in client.get(url).content.decode(), active

    for finished in (Order.Status.PICKED_UP, Order.Status.CANCELLED):
        Order.objects.filter(pk=order.pk).update(status=finished)
        html = client.get(url).content.decode()
        assert POLL not in html, finished
        assert Order.Status(finished).label in html


ORDERS_URL = reverse("orders:my_orders")


def _own_order(user, **kwargs):
    return OrderFactory(placed_by=user, rewards_account=user.rewards_account, **kwargs)


@pytest.mark.parametrize("name", ["orders:my_orders", "orders:order_detail", "orders:order_tracker"])
def test_customer_order_pages_need_a_customer_login(client, name):
    order = OrderFactory()
    url = ORDERS_URL if name == "orders:my_orders" else reverse(name, args=[order.pk])

    response = client.get(url)
    assert response.status_code == 302 and "/accounts/login/" in response.url

    client.force_login(EmployeeFactory())  # staff use the board and order history instead
    assert client.get(url).status_code == 403


@pytest.mark.parametrize("name", ["orders:order_detail", "orders:order_tracker"])
def test_another_customers_order_is_a_404(client, name):
    maya, sam = VerifiedCustomerFactory(), VerifiedCustomerFactory()
    sams = _own_order(sam)
    client.force_login(maya)

    assert client.get(reverse(name, args=[sams.pk])).status_code == 404
    assert client.get(reverse(name, args=[CartFactory(placed_by=maya).pk])).status_code == 404  # carts aren't orders


def test_orders_page_lists_only_my_orders_including_in_store_ones_and_tracks_those_in_progress(client):
    maya = VerifiedCustomerFactory()
    active = _own_order(maya, status=Order.Status.PREPARING)
    done = _own_order(maya, status=Order.Status.PICKED_UP)
    in_store = OrderFactory(  # rung up at the counter, linked to Maya's rewards account by phone
        placed_by=EmployeeFactory(),
        order_type=Order.Type.IN_STORE,
        rewards_account=maya.rewards_account,
        status=Order.Status.PICKED_UP,
    )
    other = OrderFactory(rewards_account=VerifiedCustomerFactory().rewards_account)
    client.force_login(maya)

    response = client.get(ORDERS_URL)

    assert [o.pk for o in response.context["page_obj"]] == [in_store.pk, done.pk, active.pk]
    assert [t["order"].pk for t in response.context["trackers"]] == [active.pk]
    html = response.content.decode()
    assert f"tracker-{active.pk}" in html and POLL in html
    assert f"Order #{other.pk}" not in html
    assert client.get(reverse("orders:order_detail", args=[in_store.pk])).status_code == 200


def test_status_filter_and_pages_live_in_the_url_and_htmx_gets_only_the_list(client):
    maya = VerifiedCustomerFactory()
    picked_up = [_own_order(maya, status=Order.Status.PICKED_UP) for _ in range(12)]
    _own_order(maya, status=Order.Status.CANCELLED)
    client.force_login(maya)

    response = client.get(ORDERS_URL, {"status": "picked_up", "page": 2})
    assert [o.pk for o in response.context["page_obj"]] == [picked_up[1].pk, picked_up[0].pk]  # oldest two on page 2
    html = response.content.decode()
    assert "<html" in html
    assert '<option value="picked_up" selected>' in html
    assert "?status=picked_up&amp;page=1" in html  # page links keep the filter

    partial = client.get(ORDERS_URL, {"status": "cancelled"}, headers={"HX-Request": "true"})
    assert "<html" not in partial.content.decode()
    assert len(partial.context["page_obj"]) == 1
    assert "HX-Request" in partial["Vary"]

    bogus = client.get(ORDERS_URL, {"status": "cart", "page": 99})  # ignored filter, last page
    assert bogus.status_code == 200 and bogus.context["page_obj"].number == 2


def test_receipt_shows_items_totals_payments_and_any_cancel_reason_with_refunds(client):
    from decimal import Decimal

    from orders.tests.factories import OrderItemFactory
    from payments.models import Payment

    maya = VerifiedCustomerFactory()
    order = _own_order(
        maya,
        status=Order.Status.CANCELLED,
        subtotal=Decimal("4.00"),
        discount_total=Decimal("0.00"),
        tax=Decimal("0.33"),
        total=Decimal("4.33"),
    )
    OrderItemFactory(order=order, item_size__item__name="Cherry Limeade", unit_price=Decimal("4.00"))
    Payment.objects.create(order=order, method=Payment.Method.CASH, amount=Decimal("4.33"))
    Payment.objects.create(order=order, method=Payment.Method.CASH, amount=Decimal("-4.33"))
    order.status_changes.create(
        from_status=Order.Status.PLACED,
        to_status=Order.Status.CANCELLED,
        changed_by=EmployeeFactory(),
        reason="Out of cherry syrup",
    )
    client.force_login(maya)

    html = client.get(reverse("orders:order_detail", args=[order.pk])).content.decode()

    assert "Cherry Limeade" in html and "$4.33" in html
    assert "Cancelled: Out of cherry syrup" in html
    assert "Refund · Cash" in html and "$-4.33" in html
    assert POLL not in html


def test_unverified_customer_sees_an_empty_orders_page(client):
    from accounts.tests.factories import UserFactory

    client.force_login(UserFactory())
    response = client.get(ORDERS_URL)
    assert response.status_code == 200
    assert "No orders yet" in response.content.decode()
