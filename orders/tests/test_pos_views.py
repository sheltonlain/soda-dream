from decimal import Decimal

import pytest
from django.urls import reverse

from menu.tests.factories import AddInCategoryFactory, AddInFactory, MenuCategoryFactory, make_item
from orders.models import Order
from payments.models import Payment

pytestmark = pytest.mark.django_db

POS = reverse("orders:pos")
SEND = reverse("orders:pos_send")
HTMX = {"HTTP_HX_REQUEST": "true"}


def quick_add_url(item):
    return reverse("orders:pos_quick_add", args=[item.pk])


def item_url(item):
    return reverse("orders:pos_item", args=[item.pk])


def ticket(employee):
    return Order.existing_cart(employee)


@pytest.mark.parametrize("who, expected", [("customer", 403), ("employee", 200), ("admin_user", 200)])
def test_pos_is_for_staff_only(client, request, who, expected):
    cookie = make_item(name="Sugar Cookie")
    client.force_login(request.getfixturevalue(who))

    assert client.get(POS).status_code == expected
    assert client.get(item_url(cookie)).status_code == expected
    for url in (quick_add_url(cookie), SEND, reverse("orders:pos_clear"), reverse("orders:pos_name")):
        assert client.post(url, **HTMX).status_code in ((403,) if expected == 403 else (200, 204, 302))
    if expected == 403:
        assert not Order.all_objects.exists()  # a customer never gets a draft


def test_logged_out_pos_redirects_to_login(client):
    response = client.get(POS)
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


def test_popular_tab_comes_first_and_search_spans_categories(client, employee):
    treats = MenuCategoryFactory(name="Treats")
    make_item(name="Sugar Cookie", category=treats, is_popular=True)
    make_item(name="Pretzel Bites", category=treats)
    make_item(name="Cherry Limeade", description="tart and fizzy")
    client.force_login(employee)

    page = client.get(POS).content.decode()
    assert page.index("Popular") < page.index("Treats")
    assert "Sugar Cookie" in page and "Pretzel Bites" not in page  # Popular is the default tab

    response = client.get(POS, {"q": "fizzy"}, **HTMX)
    assert [t.name for t in response.templates][0] == "orders/_pos_items.html"
    assert "Cherry Limeade" in response.content.decode() and "Sugar Cookie" not in response.content.decode()

    tab = client.get(POS, {"tab": str(treats.pk)}).content.decode()
    assert "Pretzel Bites" in tab


def test_food_goes_straight_onto_the_ticket(client, employee):
    cookie = make_item(name="Sugar Cookie", prices=("2.50",))
    client.force_login(employee)

    response = client.post(quick_add_url(cookie), **HTMX)

    assert response["HX-Retarget"] == "#pos-ticket"
    assert "Sugar Cookie" in response.content.decode()
    assert 'data-testid="pos-clear"' in response.content.decode()  # Clear appears with the first line
    line = ticket(employee).items.get()
    assert (line.quantity, line.item_size.price) == (1, Decimal("2.50"))
    assert ticket(employee).order_type == Order.Type.IN_STORE


def test_a_drink_opens_the_picker_and_adds_its_size_add_ins_and_note(client, employee):
    drink = make_item(name="Dirty Dr. Fizz", prices=("3.00", "4.00"))
    flavors = AddInCategoryFactory(name="Flavors")
    vanilla = AddInFactory(category=flavors, name="Vanilla", price=Decimal("0.50"))
    drink.allowed_add_in_categories.add(flavors)
    client.force_login(employee)
    large = drink.item_sizes.get(price=Decimal("4.00"))

    assert client.post(quick_add_url(drink), **HTMX).status_code == 200
    assert not ticket(employee).items.exists()  # a drink can't skip the picker
    assert "Vanilla" in client.get(item_url(drink), **HTMX).content.decode()

    response = client.post(
        item_url(drink),
        {"size": large.pk, "quantity": 1, f"addin_{vanilla.pk}": 2, "note": "light ice"},
        **HTMX,
    )

    assert response["HX-Retarget"] == "#pos-ticket"
    # The picker closes only after the ticket swap: closing it on receipt removes the requesting form,
    # and htmx then skips the swap (the ticket wouldn't update).
    assert "pos-picker-closed" in response["HX-Trigger-After-Settle"]
    assert "HX-Trigger" not in response
    line = ticket(employee).items.get()
    assert (line.item_size, line.note, line.line_total()) == (large, "light ice", Decimal("5.00"))
    assert "light ice" in response.content.decode()


def test_a_note_over_60_characters_is_rejected_by_the_picker(client, employee):
    drink = make_item(prices=("3.00", "4.00"))
    client.force_login(employee)
    client.get(POS)  # opens the ticket

    response = client.post(
        item_url(drink), {"size": drink.item_sizes.first().pk, "quantity": 1, "note": "x" * 61}, **HTMX
    )

    assert "HX-Retarget" not in response  # the picker stays open with the error
    assert "60 characters" in response.content.decode()
    assert not ticket(employee).items.exists()


def test_sold_out_items_and_add_ins_are_rejected_on_the_server(client, employee):
    cookie = make_item(name="Sugar Cookie", is_sold_out=True)
    drink = make_item(prices=("3.00", "4.00"))
    flavors = AddInCategoryFactory()
    cherry = AddInFactory(category=flavors, name="Cherry", is_sold_out=True)
    drink.allowed_add_in_categories.add(flavors)
    client.force_login(employee)

    response = client.post(quick_add_url(cookie), **HTMX)
    assert "sold out" in response.content.decode()
    response = client.post(
        item_url(drink), {"size": drink.item_sizes.first().pk, "quantity": 1, f"addin_{cherry.pk}": 1}, **HTMX
    )
    assert "sold out" in response.content.decode()
    assert not ticket(employee).items.exists()


def test_tapping_a_line_edits_it_and_lines_change_quantity_and_remove(client, employee):
    drink = make_item(name="Cherry Limeade", prices=("3.00", "4.00"))
    client.force_login(employee)
    small, large = drink.item_sizes.order_by("price")
    line = Order.pos_draft_for(employee).add_item(small, 1)
    edit_url = reverse("orders:pos_line_edit", args=[line.pk])

    assert 'value="' + str(small.pk) + '"' in client.get(edit_url, **HTMX).content.decode()
    client.post(edit_url, {"size": large.pk, "quantity": 1, "note": "no straw"}, **HTMX)
    line.refresh_from_db()
    assert (line.item_size, line.note) == (large, "no straw")

    client.post(reverse("orders:pos_line_quantity", args=[line.pk]), {"step": "up"}, **HTMX)
    line.refresh_from_db()
    assert line.quantity == 2
    client.post(reverse("orders:pos_line_remove", args=[line.pk]), **HTMX)
    assert not ticket(employee).items.exists()


def test_one_employee_cant_touch_another_employees_ticket(client, employee):
    from accounts.tests.factories import EmployeeFactory

    line = Order.pos_draft_for(EmployeeFactory()).add_item(make_item().item_sizes.get(), 1)
    client.force_login(employee)

    assert client.get(reverse("orders:pos_line_edit", args=[line.pk])).status_code == 404
    assert client.post(reverse("orders:pos_line_remove", args=[line.pk])).status_code == 404


def test_the_name_is_saved_on_the_ticket_and_clear_empties_it(client, employee):
    client.force_login(employee)
    Order.pos_draft_for(employee).add_item(make_item().item_sizes.get(), 2)

    assert client.post(reverse("orders:pos_name"), {"customer_name": " Casey "}, **HTMX).status_code == 204
    assert ticket(employee).customer_name == "Casey"
    assert "Clear ticket" in client.get(POS).content.decode()

    response = client.post(reverse("orders:pos_clear"))
    assert response.status_code == 302
    draft = ticket(employee)
    assert (draft.customer_name, draft.items.count()) == ("", 0)


def test_send_with_cash_opens_the_completion_screen_with_change_due(client, employee):
    cookie = make_item(name="Sugar Cookie", prices=("3.00",))
    client.force_login(employee)
    Order.pos_draft_for(employee).add_item(cookie.item_sizes.get(), 2)  # $6.00 + $0.50 tax

    response = client.post(SEND, {"customer_name": "Casey", "method": "cash", "cash_received": "$20"}, **HTMX)

    order = Order.objects.get(order_type=Order.Type.IN_STORE)
    assert response["HX-Redirect"] == reverse("orders:pos_done", args=[order.pk]) + "?change=13.50"
    assert (order.status, order.customer_name) == (Order.Status.PREPARING, "Casey")
    assert list(order.payments.values_list("method", "amount")) == [(Payment.Method.CASH, Decimal("6.50"))]

    done = client.get(response["HX-Redirect"]).content.decode()
    assert "$13.50" in done and "Casey" in done and "Preparing" in done
    assert reverse("orders:staff_board") in done and reverse("orders:pos") in done


def test_send_is_refused_on_the_server_when_cash_is_short_or_the_ticket_is_empty(client, employee):
    client.force_login(employee)
    client.get(POS)  # opens an empty ticket

    response = client.post(SEND, {"method": "store_card"}, **HTMX)
    assert "Add an item" in response.content.decode()

    Order.pos_draft_for(employee).add_item(make_item(prices=("3.00",)).item_sizes.get(), 2)
    response = client.post(SEND, {"method": "cash", "cash_received": "6.00"}, **HTMX)
    assert "cover $6.50" in response.content.decode()
    assert ticket(employee).status == Order.Status.CART
    assert not Payment.objects.exists()


def test_in_store_orders_appear_on_the_board_as_preparing_with_their_notes(client, employee):
    client.force_login(employee)
    Order.pos_draft_for(employee).add_item(make_item(name="Root Beer Float").item_sizes.get(), 1, note="light ice")
    client.post(SEND, {"customer_name": "Casey", "method": "store_card"}, **HTMX)

    board = client.get(reverse("orders:staff_board")).content.decode()
    assert "Casey" in board and "light ice" in board
