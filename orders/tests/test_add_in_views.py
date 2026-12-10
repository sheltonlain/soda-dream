import re
from decimal import Decimal

import pytest
from django.urls import reverse

from menu.tests.factories import AddInCategoryFactory, AddInFactory, make_item
from orders.models import Order

HTMX = {"HX-Request": "true"}


@pytest.fixture
def shop(db):
    """A Build Your Own drink (Bases: exactly one; Flavors: any) and a cookie that takes no add-ins."""
    bases = AddInCategoryFactory(name="Bases", min_choices=1, max_choices=1)
    flavors = AddInCategoryFactory(name="Flavors")
    creams = AddInCategoryFactory(name="Creams")
    byo = make_item(name="Build Your Own Soda", prices=["3.00"])
    byo.allowed_add_in_categories.set([bases, flavors])
    return {
        "byo": byo,
        "cookie": make_item(name="Sugar Cookie", prices=["2.50"]),
        "bases": bases,
        "flavors": flavors,
        "cola": AddInFactory(category=bases, name="Cola", price="0.00"),
        "vanilla": AddInFactory(category=flavors, name="Vanilla", price="0.50"),
        "peach": AddInFactory(category=flavors, name="Peach", price="0.50", is_sold_out=True),
        "coconut_cream": AddInFactory(category=creams, name="Coconut Cream", price="0.75"),
    }


def item_url(item):
    return reverse("menu:item", args=[item.slug])


def post_add(client, shop, **add_in_fields):
    data = {"size": shop["byo"].item_sizes.get().pk, "quantity": 1, **add_in_fields}
    return client.post(item_url(shop["byo"]), data, headers=HTMX)


def cart_lines(user):
    cart = Order.existing_cart(user)
    return list(cart.items.all()) if cart else []


def test_item_page_shows_only_allowed_add_ins_with_sold_out_disabled(client, shop):
    content = client.get(item_url(shop["byo"])).content.decode()

    assert "Cola" in content and "Vanilla" in content
    assert "Coconut Cream" not in content  # category not allowed on this item
    assert "Peach" in content and "Sold out" in content
    assert f'name="addin_{shop["peach"].pk}"' not in content  # no quantity input for a sold-out add-in


def test_item_without_add_ins_shows_no_add_in_fields(client, shop):
    content = client.get(item_url(shop["cookie"])).content.decode()

    assert 'data-testid="add-in-group"' not in content


def test_adding_with_a_base_and_extra_pumps_saves_add_ins_and_prices_the_line(client, customer, shop):
    client.force_login(customer)

    response = post_add(client, shop, **{f"cat_{shop['bases'].pk}": shop["cola"].pk, f"addin_{shop['vanilla'].pk}": 2})

    assert b"View cart" in response.content
    (line,) = cart_lines(customer)
    assert line.add_in_quantities() == {shop["cola"]: 1, shop["vanilla"]: 2}
    assert line.line_total() == Decimal("4.00")


def test_adding_build_your_own_without_a_base_is_rejected(client, customer, shop):
    client.force_login(customer)

    response = post_add(client, shop, **{f"addin_{shop['vanilla'].pk}": 1})

    assert b"This field is required" in response.content
    assert cart_lines(customer) == []


def test_posting_a_sold_out_add_in_directly_is_rejected(client, customer, shop):
    client.force_login(customer)

    response = post_add(client, shop, **{f"cat_{shop['bases'].pk}": shop["cola"].pk, f"addin_{shop['peach'].pk}": 1})

    assert b"Peach is sold out" in response.content
    assert cart_lines(customer) == []


@pytest.fixture
def byo_line(customer, shop):
    return Order.cart_for(customer).add_item(shop["byo"].item_sizes.get(), 1, {shop["cola"]: 1, shop["vanilla"]: 2})


def test_cart_shows_add_ins_as_small_text_with_quantity_and_price(client, customer, byo_line):
    client.force_login(customer)

    text = " ".join(client.get(reverse("orders:cart")).content.decode().split())

    assert 'data-testid="line-add-ins"' in text
    assert "2× Vanilla +$1.00" in text
    assert "Cola" in text
    assert "$4.00" in text


def test_cart_hints_when_an_add_in_sold_out(client, customer, shop, byo_line):
    shop["vanilla"].is_sold_out = True
    shop["vanilla"].save()
    client.force_login(customer)

    text = " ".join(client.get(reverse("orders:cart")).content.decode().split())

    assert "An add-in is sold out today. Edit this line to check out." in text


def test_edit_form_is_prefilled_and_saves_new_add_ins(client, customer, shop, byo_line):
    client.force_login(customer)
    url = reverse("orders:cart_line_edit", args=[byo_line.pk])

    form = client.get(url, headers=HTMX).content.decode()
    assert re.search(rf'value="{shop["cola"].pk}"[^>]*\schecked', form)
    assert f'name="addin_{shop["vanilla"].pk}" value="2"' in form

    data = {"size": byo_line.item_size_id, "quantity": 1, f"cat_{shop['bases'].pk}": shop["cola"].pk}
    client.post(url, {**data, f"addin_{shop['vanilla'].pk}": 0}, headers=HTMX)

    assert byo_line.add_in_quantities() == {shop["cola"]: 1}


def test_edit_that_breaks_add_in_rules_keeps_the_line(client, customer, shop, byo_line):
    shop["vanilla"].is_sold_out = True
    shop["vanilla"].save()
    client.force_login(customer)
    data = {"size": byo_line.item_size_id, "quantity": 1, f"cat_{shop['bases'].pk}": shop["cola"].pk}

    response = client.post(
        reverse("orders:cart_line_edit", args=[byo_line.pk]), {**data, f"addin_{shop['vanilla'].pk}": 3}, headers=HTMX
    )

    assert b"Vanilla is sold out" in response.content
    assert byo_line.add_in_quantities() == {shop["cola"]: 1, shop["vanilla"]: 2}


def test_raising_quantity_rechecks_add_ins(client, customer, shop, byo_line):
    shop["vanilla"].is_sold_out = True
    shop["vanilla"].save()
    client.force_login(customer)

    response = client.post(reverse("orders:cart_line_quantity", args=[byo_line.pk]), {"quantity": 2}, headers=HTMX)

    assert b"Vanilla is sold out" in response.content
    byo_line.refresh_from_db()
    assert byo_line.quantity == 1
