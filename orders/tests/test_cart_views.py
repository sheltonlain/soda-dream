from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.tests.factories import TEST_PASSWORD, UserFactory
from menu.tests.factories import make_item
from orders.models import Order
from orders.tests.factories import CartFactory, OrderItemFactory

HTMX = {"HX-Request": "true"}


@pytest.fixture
def drink(db):
    return make_item(name="Cherry Fizz", prices=["3.00", "4.00"])


def item_url(item):
    return reverse("menu:item", args=[item.slug])


def add(client, item, size_index=0, quantity=1, **kwargs):
    item_size = list(item.item_sizes.all())[size_index]
    return client.post(item_url(item), {"size": item_size.pk, "quantity": quantity}, **kwargs)


# --- Item page -------------------------------------------------------------------------------


def test_item_page_is_public_and_lists_sizes(client, drink):
    response = client.get(item_url(drink))

    assert response.status_code == 200
    assert b"Cherry Fizz" in response.content
    assert b"$4.00" in response.content


def test_item_page_404s_for_archived_items(client, db):
    item = make_item(is_active=False)

    assert client.get(item_url(item)).status_code == 404


def test_logged_out_add_redirects_to_login(client, drink):
    response = add(client, drink)

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))
    assert not Order.all_objects.exists()


def test_logged_out_htmx_add_sends_browser_to_login(client, drink):
    url = item_url(drink)
    response = add(client, drink, headers={**HTMX, "HX-Current-URL": f"http://testserver{url}"})

    assert response["HX-Redirect"] == f"{reverse('accounts:login')}?next={url}"


def test_staff_cannot_add_to_an_online_cart(client, employee, drink):
    client.force_login(employee)

    assert add(client, drink).status_code == 403


def test_htmx_add_creates_cart_and_confirms_with_view_cart_link(client, customer, drink):
    client.force_login(customer)

    response = add(client, drink, size_index=1, quantity=2, headers=HTMX)

    assert [t.name for t in response.templates][0] == "menu/_add_to_cart.html"
    assert b"View cart" in response.content
    assert b'id="nav-cart"' in response.content and b"hx-swap-oob" in response.content
    cart = Order.existing_cart(customer)
    assert cart.calculate_subtotal() == Decimal("8.00")


def test_non_htmx_add_redirects_to_cart(client, customer, drink):
    client.force_login(customer)

    response = add(client, drink)

    assert response.status_code == 302
    assert response["Location"] == reverse("orders:cart")


def test_posting_a_sold_out_item_directly_is_rejected(client, customer, db):
    item = make_item(is_sold_out=True)
    client.force_login(customer)

    response = add(client, item, headers=HTMX)

    assert b"sold out" in response.content
    assert not Order.all_objects.filter(items__isnull=False).exists()


def test_posting_another_items_size_is_rejected(client, customer, drink):
    other_size = make_item().item_sizes.get()
    client.force_login(customer)

    client.post(item_url(drink), {"size": other_size.pk, "quantity": 1})

    assert not Order.all_objects.filter(items__isnull=False).exists()


# --- Cart page -------------------------------------------------------------------------------


@pytest.fixture
def line(customer, drink):
    return OrderItemFactory(order=Order.cart_for(customer), item_size=drink.item_sizes.first(), quantity=2)


def test_cart_requires_login(client, db):
    response = client.get(reverse("orders:cart"))

    assert response.status_code == 302


def test_cart_page_shows_lines_and_subtotal(client, customer, line):
    client.force_login(customer)

    response = client.get(reverse("orders:cart"))

    assert b"Cherry Fizz" in response.content
    assert b"$6.00" in response.content
    assert b'id="nav-cart"' in response.content


def test_sold_out_cart_line_hints_to_remove_it(client, customer, line):
    client.force_login(customer)
    assert b"Remove it to check out" not in client.get(reverse("orders:cart")).content

    line.item_size.item.is_sold_out = True
    line.item_size.item.save()

    text = " ".join(client.get(reverse("orders:cart")).content.decode().split())  # collapse template whitespace
    assert "Sold out today. Remove it to check out." in text


def test_cart_survives_logout_and_login(client, customer, line):
    client.force_login(customer)
    client.post(reverse("accounts:logout"))
    assert client.login(username=customer.username, password=TEST_PASSWORD)

    assert b"Cherry Fizz" in client.get(reverse("orders:cart")).content


def test_htmx_quantity_change_returns_cart_partial(client, customer, line):
    client.force_login(customer)

    response = client.post(reverse("orders:cart_line_quantity", args=[line.pk]), {"quantity": 3}, headers=HTMX)

    assert [t.name for t in response.templates][0] == "orders/_cart.html"
    assert b"<html" not in response.content
    line.refresh_from_db()
    assert line.quantity == 3


def test_invalid_quantity_shows_error_and_keeps_line(client, customer, line):
    client.force_login(customer)

    response = client.post(reverse("orders:cart_line_quantity", args=[line.pk]), {"quantity": 0}, headers=HTMX)

    assert b"between 1 and 20" in response.content
    line.refresh_from_db()
    assert line.quantity == 2


def test_htmx_remove_deletes_line(client, customer, line):
    client.force_login(customer)

    response = client.post(reverse("orders:cart_line_remove", args=[line.pk]), headers=HTMX)

    assert b"Your cart is empty" in response.content
    assert not line.order.items.exists()


def test_htmx_edit_shows_inline_form_then_saves(client, customer, line, drink):
    client.force_login(customer)
    url = reverse("orders:cart_line_edit", args=[line.pk])
    large = drink.item_sizes.last()

    form = client.get(url, headers=HTMX)
    assert [t.name for t in form.templates][0] == "orders/_cart_line_edit.html"

    response = client.post(url, {"size": large.pk, "quantity": 1}, headers=HTMX)
    assert [t.name for t in response.templates][0] == "orders/_cart.html"
    line.refresh_from_db()
    assert line.item_size == large


def test_htmx_edit_error_retargets_the_row(client, customer, line):
    line.item_size.item.is_sold_out = True
    line.item_size.item.save()
    client.force_login(customer)

    response = client.post(
        reverse("orders:cart_line_edit", args=[line.pk]), {"size": line.item_size_id, "quantity": 1}, headers=HTMX
    )

    assert response["HX-Retarget"] == f"#line-{line.pk}"
    assert b"sold out" in response.content


@pytest.mark.parametrize("name", ["orders:cart_line_quantity", "orders:cart_line_remove", "orders:cart_line_edit"])
def test_another_customers_line_is_404(client, line, name):
    client.force_login(UserFactory())

    assert client.post(reverse(name, args=[line.pk]), {"quantity": 1}).status_code == 404


def test_placed_order_lines_are_404_on_cart_urls(client, customer, db):
    placed_line = OrderItemFactory(order=CartFactory(placed_by=customer, status=Order.Status.PLACED))
    client.force_login(customer)

    assert client.post(reverse("orders:cart_line_remove", args=[placed_line.pk])).status_code == 404


def test_staff_get_403_on_cart(client, employee):
    client.force_login(employee)

    assert client.get(reverse("orders:cart")).status_code == 403
