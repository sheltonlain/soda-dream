from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.tests.factories import RewardsAccountFactory, UserFactory, VerifiedCustomerFactory
from menu.tests.factories import make_item
from orders.models import Order
from orders.tests.factories import CartFactory, OrderFactory, OrderItemFactory
from orders.tests.test_slots import at
from payments.models import GiftCard, Payment
from payments.tests.factories import GiftCardFactory

HTMX = {"HX-Request": "true"}
CHECKOUT = reverse("orders:checkout")
SUMMARY = reverse("orders:checkout_summary")
CHOOSE = reverse("orders:checkout_gift_card")
ADD = reverse("orders:checkout_gift_card_add")
PLACE = reverse("orders:checkout_place")
COMPLETE = reverse("orders:checkout_complete")


@pytest.fixture(autouse=True)
def _no_stripe_keys(settings):
    settings.STRIPE_SECRET_KEY = settings.STRIPE_PUBLISHABLE_KEY = ""


@pytest.fixture
def cart(shop, client):
    """A verified customer's cart: 2 × $3.00 ($6.50 with tax), 14:30 pickup. Logged in."""
    user = VerifiedCustomerFactory()
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30))
    OrderItemFactory(order=cart, item_size=make_item(prices=["3.00"]).item_sizes.get(), quantity=2)
    client.force_login(user)
    return cart


def place(client, cart):
    return client.post(PLACE, {"order": cart.pk})


# --- Access ----------------------------------------------------------------------------------


@pytest.mark.parametrize("url", [CHOOSE, ADD, PLACE])
def test_logged_out_posts_redirect_to_login(client, db, url):
    response = client.post(url)

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


@pytest.mark.parametrize("url", [CHOOSE, ADD, PLACE])
def test_staff_cant_use_customer_checkout(client, employee, url):
    client.force_login(employee)

    assert client.post(url).status_code == 403


def test_customers_cant_place_or_view_another_customers_order(client, cart):
    other = VerifiedCustomerFactory()
    client.force_login(other)

    assert place(client, cart).status_code == 404
    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART

    client.force_login(cart.placed_by)
    place(client, cart)
    client.force_login(other)
    assert client.get(COMPLETE, {"order": cart.pk}).status_code == 404


# --- Choosing and adding gift cards ------------------------------------------------------------


def test_adding_an_unowned_code_claims_it_and_uses_it(client, cart):
    card = GiftCardFactory(code="DEMO2026GIFT0050", balance=Decimal("50.00"))

    response = client.post(ADD, {"code": "demo-2026-gift-0050"}, headers=HTMX)

    assert response.status_code == 200
    assert "checkout-changed" in response["HX-Trigger"]
    card.refresh_from_db()
    cart.refresh_from_db()
    assert card.owner == cart.placed_by.rewards_account
    assert cart.gift_card == card
    assert response.context["chosen_gift_card_id"] == card.pk


def test_adding_a_code_owned_by_another_account_is_refused(client, cart):
    card = GiftCardFactory(owner=RewardsAccountFactory())

    response = client.post(ADD, {"code": card.code}, headers=HTMX)

    assert "belongs to another account" in response.context["gift_card_error"]
    card.refresh_from_db()
    cart.refresh_from_db()
    assert card.owner != cart.placed_by.rewards_account
    assert cart.gift_card is None


def test_an_unknown_code_shows_an_error(client, cart):
    response = client.post(ADD, {"code": "NOPE"}, headers=HTMX)

    assert "couldn't find" in response.context["gift_card_error"]


def test_choosing_a_saved_card_and_then_none(client, cart):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account)

    client.post(CHOOSE, {"gift_card": card.pk}, headers=HTMX)
    cart.refresh_from_db()
    assert cart.gift_card == card

    client.post(CHOOSE, {"gift_card": ""}, headers=HTMX)
    cart.refresh_from_db()
    assert cart.gift_card is None


def test_choosing_someone_elses_card_is_refused(client, cart):
    card = GiftCardFactory(owner=RewardsAccountFactory())

    response = client.post(CHOOSE, {"gift_card": card.pk}, headers=HTMX)

    assert response.context["gift_card_error"]
    cart.refresh_from_db()
    assert cart.gift_card is None


def test_checkout_lists_only_my_cards_with_money_left(client, cart):
    account = cart.placed_by.rewards_account
    mine = GiftCardFactory(owner=account)
    empty = GiftCardFactory(owner=account, balance=Decimal("1.00"))
    empty.redeem(Decimal("1.00"))
    GiftCardFactory(owner=RewardsAccountFactory())

    response = client.get(CHECKOUT)

    assert list(response.context["gift_cards"]) == [mine]


def test_an_unverified_customer_cant_add_gift_cards(client, shop):
    user = UserFactory()
    CartFactory(placed_by=user)
    client.force_login(user)
    card = GiftCardFactory()

    response = client.post(ADD, {"code": card.code}, headers=HTMX)

    assert "Verify your phone" in response.context["gift_card_error"]
    card.refresh_from_db()
    assert card.owner is None


def test_a_chosen_card_that_ran_out_is_dropped_with_a_notice(client, cart):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("2.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)
    card.redeem(Decimal("2.00"))  # spent at the counter

    response = client.get(CHECKOUT)

    assert "can't be used anymore" in response.context["gift_card_notice"]
    cart.refresh_from_db()
    assert cart.gift_card is None


# --- Summary -------------------------------------------------------------------------------------


def test_summary_shows_gift_card_and_amount_due(client, cart):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("5.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)

    response = client.get(SUMMARY, headers=HTMX)

    assert response.context["gift_card_amount"] == Decimal("5.00")
    assert response.context["amount_due"] == Decimal("1.50")
    content = response.content.decode()
    assert 'data-testid="card-unavailable"' in content  # no Stripe keys, and $1.50 is left to pay
    assert 'data-testid="place-order"' not in content


def test_summary_offers_place_order_when_the_gift_card_covers_everything(client, cart):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("50.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)

    response = client.get(SUMMARY, headers=HTMX)

    assert response.context["amount_due"] == Decimal("0.00")
    content = response.content.decode()
    assert 'data-testid="place-order"' in content
    assert 'data-testid="card-unavailable"' not in content


# --- Placing and confirming ---------------------------------------------------------------------


@pytest.fixture
def covered_cart(cart):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("50.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)
    return cart


def test_placing_redirects_to_the_confirmation_and_empties_the_cart(client, covered_cart):
    response = place(client, covered_cart)

    assert response.status_code == 302
    assert response["Location"] == f"{COMPLETE}?order={covered_cart.pk}"
    page = client.get(response["Location"])
    assert page.status_code == 200
    content = page.content.decode()
    assert f"Order #{covered_cart.pk}" in content
    assert "today 2:30 PM" in content
    assert "$6.50" in content
    assert page.context["cart_count"] == 0  # navbar Cart button
    assert Order.existing_cart(covered_cart.placed_by) is None


def test_posting_twice_and_refreshing_place_one_order(client, covered_cart):
    first = place(client, covered_cart)
    second = place(client, covered_cart)  # double-click
    client.get(first["Location"])
    client.get(first["Location"])  # refresh the confirmation

    assert first["Location"] == second["Location"]
    assert Order.objects.count() == 1
    assert Payment.objects.count() == 1
    assert GiftCard.objects.get().balance == Decimal("43.50")


def test_a_sold_out_item_at_placement_shows_a_message_and_charges_nothing(client, covered_cart, employee):
    covered_cart.items.get().item_size.item.set_sold_out(True, employee)

    response = client.post(PLACE, {"order": covered_cart.pk}, follow=True)

    assert response.redirect_chain[-1][0] == CHECKOUT
    messages = [str(m) for m in response.context["messages"]]
    assert any("sold" in m.lower() for m in messages)
    assert Order.all_objects.get(pk=covered_cart.pk).status == Order.Status.CART
    assert GiftCard.objects.get().balance == Decimal("50.00")


def test_a_full_slot_at_placement_shows_a_message_and_charges_nothing(client, covered_cart, monkeypatch):
    # The page checks pass, then the slot fills before placement re-checks it inside its transaction.
    monkeypatch.setattr("orders.models.Order.checkout_blocker", lambda self, user, slots: None)
    OrderFactory.create_batch(2, pickup_time=covered_cart.pickup_time)

    response = client.post(PLACE, {"order": covered_cart.pk}, follow=True)

    messages = [str(m) for m in response.context["messages"]]
    assert any("pickup time is no longer available" in m for m in messages)
    assert Order.all_objects.get(pk=covered_cart.pk).status == Order.Status.CART
    assert not Payment.objects.exists()


def test_placing_without_enough_gift_card_is_refused(client, cart):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("1.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)

    response = client.post(PLACE, {"order": cart.pk}, follow=True)

    assert response.redirect_chain[-1][0] == CHECKOUT
    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART


def test_the_confirmation_page_needs_a_placed_order(client, cart):
    assert client.get(COMPLETE, {"order": cart.pk}).status_code == 404  # still a cart
    assert client.get(COMPLETE, {"order": "abc"}).status_code == 404


@pytest.mark.parametrize("url", [CHECKOUT, reverse("orders:cart")])
def test_cart_and_checkout_are_never_cached_so_back_reloads_them(client, cart, url):
    response = client.get(url)

    assert "no-store" in response["Cache-Control"]
    assert "data-reload-on-back" in response.content.decode()
