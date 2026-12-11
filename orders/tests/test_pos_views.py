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


# --- Phase 18: rewards and gift cards on the POS ---


def test_new_pos_rewards_and_gift_card_urls_are_staff_only(client, customer):
    from accounts.tests.factories import EmployeeFactory

    line = Order.pos_draft_for(EmployeeFactory()).add_item(make_item().item_sizes.get(), 1)
    client.force_login(customer)
    urls = [
        reverse(name)
        for name in (
            "orders:pos_rewards_lookup",
            "orders:pos_rewards_create",
            "orders:pos_rewards_unlink",
            "orders:pos_rewards_name",
            "orders:pos_gift_card",
            "orders:pos_gift_card_remove",
        )
    ] + [reverse("orders:pos_line_reward", args=[line.pk]), reverse("orders:pos_line_reward_remove", args=[line.pk])]
    for url in urls:
        assert client.post(url, {"phone": "8065551234", "code": "X"}, **HTMX).status_code == 403
    assert client.get(reverse("orders:pos_ticket")).status_code == 403


def test_phone_lookup_links_an_account_or_offers_to_create_one(client, employee):
    from accounts.models import RewardsAccount
    from accounts.tests.factories import RewardsAccountFactory, VerifiedCustomerFactory

    regular = VerifiedCustomerFactory(first_name="Jordan", last_name="Lee")
    client.force_login(employee)
    lookup = reverse("orders:pos_rewards_lookup")

    response = client.post(lookup, {"phone": regular.phone}, **HTMX)
    page = response.content.decode()
    assert ticket(employee).rewards_account == regular.rewards_account
    assert "Jordan Lee" in page and 'data-testid="confirm-name"' in page
    assert "pos-ticket-stale" in response["HX-Trigger"]  # the ticket reloads to show reward options

    client.post(reverse("orders:pos_rewards_unlink"), **HTMX)
    assert ticket(employee).rewards_account is None

    response = client.post(lookup, {"phone": "(806) 555-4321"}, **HTMX)
    assert 'data-testid="pos-not-found"' in response.content.decode()
    assert ticket(employee).rewards_account is None and not RewardsAccount.objects.filter(phone="8065554321").exists()

    response = client.post(reverse("orders:pos_rewards_create"), {"phone": "(806) 555-4321"}, **HTMX)
    created = RewardsAccount.objects.get(phone="8065554321")
    assert created.user is None
    assert ticket(employee).rewards_account == created
    assert "Walk-in" in response.content.decode()

    response = client.post(lookup, {"phone": "123"}, **HTMX)
    assert "10-digit" in response.content.decode()
    RewardsAccountFactory(phone="8065550000")
    response = client.post(reverse("orders:pos_rewards_create"), {"phone": "8065550000"}, **HTMX)
    assert "already has a rewards account" in response.content.decode()


def test_rewards_show_only_on_eligible_lines_with_a_name_reminder_and_apply(client, employee):
    from accounts.tests.factories import RewardsAccountFactory
    from menu.tests.factories import RewardItemFactory

    drinks = MenuCategoryFactory(name="Drinks")
    treats = MenuCategoryFactory(name="Treats")
    soda = make_item(name="Cherry Limeade", category=drinks, prices=("3.00",))
    cookie = make_item(name="Sugar Cookie", category=treats, prices=("2.00",))
    reward = RewardItemFactory(name="Free Drink", points_cost=50, categories=[drinks])
    account = RewardsAccountFactory(points_balance=60)
    draft = Order.pos_draft_for(employee)
    soda_line = draft.add_item(soda.item_sizes.get(), 1)
    cookie_line = draft.add_item(cookie.item_sizes.get(), 1)
    draft.set_rewards_account(account, by=employee)
    client.force_login(employee)

    page = client.get(reverse("orders:pos_ticket"), **HTMX).content.decode()
    assert page.count('data-testid="pos-reward-option"') == 1  # the soda, not the cookie
    assert "Check the customer's name first" in page

    response = client.post(reverse("orders:pos_line_reward", args=[cookie_line.pk]), {"reward": reward.pk}, **HTMX)
    assert "can&#x27;t be used on Sugar Cookie" in response.content.decode()
    response = client.post(reverse("orders:pos_line_reward", args=[soda_line.pk]), {"reward": reward.pk}, **HTMX)
    soda_line.refresh_from_db()
    assert (soda_line.reward_item, soda_line.points_spent) == (reward, 50)
    assert 'data-testid="pos-applied-reward"' in response.content.decode()

    response = client.post(SEND, {"method": "store_card"}, **HTMX)  # $2.00 cookie + tax
    order = Order.objects.get(order_type=Order.Type.IN_STORE)
    assert order.total == Decimal("2.17")
    account.refresh_from_db()
    assert account.points_balance == 10
    done = client.get(response["HX-Redirect"]).content.decode()
    assert "50 pts redeemed" in done


def test_a_gift_card_by_code_lowers_the_amount_due_and_send_records_both_payments(client, employee):
    from payments.tests.factories import GiftCardFactory

    card = GiftCardFactory(code="DEMO2026GIFT0005", balance=Decimal("5.00"))
    client.force_login(employee)
    Order.pos_draft_for(employee).add_item(make_item(prices=("3.00",)).item_sizes.get(), 2)  # $6.50

    response = client.post(reverse("orders:pos_gift_card"), {"code": "nope"}, **HTMX)
    assert "couldn&#x27;t find" in response.content.decode()
    response = client.post(reverse("orders:pos_gift_card"), {"code": "demo-2026-gift-0005"}, **HTMX)
    page = response.content.decode()
    assert ticket(employee).gift_card == card
    assert 'data-total="1.50"' in page and "$1.50" in page

    response = client.post(SEND, {"method": "cash", "cash_received": "2"}, **HTMX)
    order = Order.objects.get(order_type=Order.Type.IN_STORE)
    assert response["HX-Redirect"].endswith("?change=0.50")
    assert list(order.payments.values_list("method", "amount")) == [
        (Payment.Method.GIFT_CARD, Decimal("5.00")),
        (Payment.Method.CASH, Decimal("1.50")),
    ]
    assert "••••0005" in client.get(response["HX-Redirect"]).content.decode()


def test_clearing_the_ticket_removes_the_rewards_account_and_gift_card(client, employee):
    from accounts.tests.factories import RewardsAccountFactory
    from payments.tests.factories import GiftCardFactory

    draft = Order.pos_draft_for(employee)
    draft.add_item(make_item().item_sizes.get(), 1)
    draft.set_rewards_account(RewardsAccountFactory(), by=employee)
    draft.set_ticket_gift_card(GiftCardFactory(), by=employee)
    client.force_login(employee)

    client.post(reverse("orders:pos_clear"))

    draft = ticket(employee)
    assert (draft.rewards_account, draft.gift_card, draft.items.count()) == (None, None, 0)


def test_walk_in_names_are_saved_shown_and_fill_in_the_ticket(client, employee):
    from accounts.models import RewardsAccount
    from accounts.tests.factories import RewardsAccountFactory

    client.force_login(employee)
    client.get(POS)  # opens the ticket

    response = client.post(reverse("orders:pos_rewards_create"), {"phone": "8065554321", "name": "Jordan"}, **HTMX)
    page = response.content.decode()
    assert RewardsAccount.objects.get(phone="8065554321").name == "Jordan"
    assert ticket(employee).customer_name == "Jordan"  # the empty ticket name is filled in
    assert 'id="pos-name-field" hx-swap-oob="true"' in page and 'value="Jordan"' in page

    response = client.post(reverse("orders:pos_rewards_name"), {"name": "Jordan Lee"}, **HTMX)
    assert "Jordan Lee" in response.content.decode()
    assert RewardsAccount.objects.get(phone="8065554321").name == "Jordan Lee"

    # A name already typed on the ticket is kept, and the reward confirm shows the account's name.
    RewardsAccountFactory(phone="8065550000", name="Sam Smith")
    client.post(reverse("orders:pos_rewards_unlink"), **HTMX)
    client.post(reverse("orders:pos_name"), {"customer_name": "Sam's sister"}, **HTMX)
    response = client.post(reverse("orders:pos_rewards_lookup"), {"phone": "8065550000"}, **HTMX)
    assert "Sam Smith" in response.content.decode() and "hx-swap-oob" not in response.content.decode()
    assert ticket(employee).customer_name == "Sam's sister"


def test_the_ticket_name_follows_the_account_name_until_staff_type_their_own(client, employee):
    from accounts.tests.factories import RewardsAccountFactory

    RewardsAccountFactory(phone="8065550000", name="Riley Walker")
    client.force_login(employee)
    client.post(reverse("orders:pos_rewards_lookup"), {"phone": "8065550000"}, **HTMX)
    assert ticket(employee).customer_name == "Riley Walker"

    response = client.post(reverse("orders:pos_rewards_name"), {"name": "Riley W."}, **HTMX)
    assert ticket(employee).customer_name == "Riley W."  # renamed along with the account
    assert 'hx-swap-oob="true"' in response.content.decode() and 'value="Riley W."' in response.content.decode()

    response = client.post(reverse("orders:pos_rewards_unlink"), **HTMX)
    assert ticket(employee).customer_name == ""  # it was the account's name, so it goes with the account
    assert 'hx-swap-oob="true"' in response.content.decode()

    client.post(reverse("orders:pos_rewards_lookup"), {"phone": "8065550000"}, **HTMX)
    client.post(reverse("orders:pos_name"), {"customer_name": "Riley's sister"}, **HTMX)
    client.post(reverse("orders:pos_rewards_name"), {"name": "Riley Walker"}, **HTMX)
    client.post(reverse("orders:pos_rewards_unlink"), **HTMX)
    assert ticket(employee).customer_name == "Riley's sister"  # a name staff typed is never touched


def test_item_buttons_show_prices_to_the_cent(client, employee):
    make_item(name="Cherry Limeade", prices=("2.95", "3.65"), is_popular=True)
    make_item(name="Sugar Cookie", prices=("2.50",), is_popular=True)
    client.force_login(employee)

    page = client.get(POS).content.decode()

    assert "from $2.95 " in page and "$2.50 " in page
    assert "2.9500" not in page and "$2.5 " not in page


def test_any_line_food_included_can_take_a_note(client, employee):
    cookie = make_item(name="Sugar Cookie", prices=("2.50",))
    client.force_login(employee)
    client.post(quick_add_url(cookie), **HTMX)
    line = ticket(employee).items.get()
    note_url = reverse("orders:pos_line_note", args=[line.pk])

    assert note_url in client.get(reverse("orders:pos_ticket"), **HTMX).content.decode()  # "+ Note" on the line
    assert 'name="note"' in client.get(note_url, **HTMX).content.decode()

    response = client.post(note_url, {"note": "x" * 61}, **HTMX)
    assert "60 characters" in response.content.decode()
    response = client.post(note_url, {"note": " warmed up "}, **HTMX)
    assert response["HX-Retarget"] == "#pos-ticket" and "warmed up" in response.content.decode()
    line.refresh_from_db()
    assert line.note == "warmed up"

    from accounts.tests.factories import EmployeeFactory

    client.force_login(EmployeeFactory())
    assert client.get(note_url).status_code == 404  # another employee's ticket


def test_clear_ticket_shows_once_anything_is_on_the_ticket(client, employee):
    from accounts.tests.factories import RewardsAccountFactory

    client.force_login(employee)
    assert 'data-testid="pos-clear"' not in client.get(POS).content.decode()  # nothing to clear yet
    Order.pos_draft_for(employee).set_rewards_account(RewardsAccountFactory(), by=employee)
    assert 'data-testid="pos-clear"' in client.get(POS).content.decode()


def test_picker_for_an_item_without_sizes_hides_the_size_choice(client, employee):
    from menu.models import Size
    from menu.tests.factories import MenuItemFactory, MenuItemSizeFactory

    treat = MenuItemFactory(name="Dream Treat", has_sizes=False)
    one = MenuItemSizeFactory(item=treat, size=Size.objects.one_size())
    extras = AddInCategoryFactory(name="Extras")
    AddInFactory(category=extras, name="Sprinkles")
    treat.allowed_add_in_categories.add(extras)  # add-ins open the picker
    client.force_login(employee)

    html = client.get(item_url(treat), **HTMX).content.decode()

    assert "Sprinkles" in html
    assert "Regular" not in html and 'aria-label="Size"' not in html
    assert f'type="hidden" name="size" value="{one.pk}"' in html
