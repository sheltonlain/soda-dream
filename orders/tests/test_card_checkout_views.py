from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from accounts.tests.factories import VerifiedCustomerFactory
from menu.tests.factories import make_item
from orders.models import Order
from orders.tests.factories import CartFactory, OrderFactory, OrderItemFactory
from orders.tests.test_slots import at
from payments.models import Payment
from payments.tests.factories import GiftCardFactory

HTMX = {"HX-Request": "true"}
CHECKOUT = reverse("orders:checkout")
SUMMARY = reverse("orders:checkout_summary")
PAY = reverse("orders:checkout_pay")
COMPLETE = reverse("orders:checkout_complete")


@pytest.fixture
def cart(shop, client):
    """A verified customer's cart: 2 × $3.00 ($6.50 with tax), 14:30 pickup, no gift card. Logged in."""
    user = VerifiedCustomerFactory()
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30))
    OrderItemFactory(order=cart, item_size=make_item(prices=["3.00"]).item_sizes.get(), quantity=2)
    client.force_login(user)
    return cart


def back_from_stripe(client, cart, charge):
    """The browser returning from the card form, as Stripe.js sends it."""
    return client.get(
        COMPLETE, {"order": cart.pk, "payment_intent": charge.processor_id, "redirect_status": charge.status}
    )


# --- Access ----------------------------------------------------------------------------------


def test_logged_out_pay_redirects_to_login(client, db):
    response = client.post(PAY)

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


def test_staff_cant_pay(client, employee):
    client.force_login(employee)

    assert client.post(PAY).status_code == 403


def test_a_customer_cant_complete_another_customers_cart(client, cart, fake_gateway):
    charge = fake_gateway.charge(650, cart.pk)
    client.force_login(VerifiedCustomerFactory())

    assert back_from_stripe(client, cart, charge).status_code == 404
    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART


# --- The card form -------------------------------------------------------------------------------


def test_checkout_shows_the_card_form_when_card_payments_are_set_up(client, cart, fake_gateway):
    content = client.get(CHECKOUT).content.decode()

    assert 'id="card-section"' in content
    assert "pk_test_fake" in content
    assert 'data-testid="card-due"' in content
    assert 'data-amount-cents="650"' in content


def test_no_card_form_without_stripe_keys(client, cart, settings):
    settings.STRIPE_SECRET_KEY = settings.STRIPE_PUBLISHABLE_KEY = ""

    content = client.get(CHECKOUT).content.decode()

    assert 'id="card-section"' not in content
    assert 'data-testid="card-unavailable"' in content


def test_summary_updates_the_amount_due_on_the_card(client, cart, fake_gateway):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("2.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)

    content = client.get(SUMMARY, headers=HTMX).content.decode()

    assert 'data-amount-cents="450"' in content


# --- Pay -----------------------------------------------------------------------------------------


def test_pay_prepares_a_card_payment_for_the_amount_left_and_reuses_it(client, cart, fake_gateway):
    data = client.post(PAY).json()

    cart.refresh_from_db()
    payment = fake_gateway.payments[cart.processor_payment_id]
    assert (payment.amount_cents, payment.order_id) == (650, cart.pk)
    assert data["client_secret"] == payment.client_secret
    assert data["return_url"].endswith(f"{COMPLETE}?order={cart.pk}")

    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("2.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)
    client.post(PAY)  # clicked again after choosing a gift card

    cart.refresh_from_db()
    assert list(fake_gateway.payments) == [payment.processor_id]
    assert fake_gateway.payments[payment.processor_id].amount_cents == 450


def test_pay_re_checks_the_cart_first(client, cart, fake_gateway):
    cart.set_pickup_time(None, [])

    response = client.post(PAY)

    assert response.status_code == 400
    assert response.json()["error"] == "Choose a pickup time."
    assert fake_gateway.payments == {}


def test_pay_is_refused_when_the_gift_card_covers_everything(client, cart, fake_gateway):
    card = GiftCardFactory(owner=cart.placed_by.rewards_account, balance=Decimal("50.00"))
    cart.set_gift_card(card, cart.placed_by.rewards_account)

    response = client.post(PAY)

    assert response.status_code == 400
    assert fake_gateway.payments == {}


def test_pay_without_stripe_keys_is_refused(client, cart, settings):
    settings.STRIPE_SECRET_KEY = settings.STRIPE_PUBLISHABLE_KEY = ""

    response = client.post(PAY)

    assert response.status_code == 400
    assert "unavailable" in response.json()["error"]


def test_pay_places_a_cart_that_was_already_paid(client, cart, fake_gateway):
    charge = fake_gateway.charge(650, cart.pk)  # paid, but the tab closed before the redirect
    cart.set_processor_payment_id(charge.processor_id)

    data = client.post(PAY).json()

    assert data["redirect"] == f"{COMPLETE}?order={cart.pk}"
    assert Order.objects.get(pk=cart.pk).status == Order.Status.PLACED


# --- Returning from the card form --------------------------------------------------------------


def test_returning_after_a_successful_card_payment_places_the_order(client, cart, fake_gateway):
    charge = fake_gateway.charge(650, cart.pk)

    response = back_from_stripe(client, cart, charge)

    assert response.status_code == 302
    assert response["Location"] == f"{COMPLETE}?order={cart.pk}"  # the plain URL: refresh only shows the order
    page = client.get(response["Location"])
    assert [p.description for p in page.context["payments"]] == ["Card (online) ••••4242"]
    assert Order.objects.get(pk=cart.pk).total == Decimal("6.50")


def test_returning_twice_places_one_order(client, cart, fake_gateway):
    charge = fake_gateway.charge(650, cart.pk)

    back_from_stripe(client, cart, charge)
    response = back_from_stripe(client, cart, charge)

    assert response["Location"] == f"{COMPLETE}?order={cart.pk}"
    assert Payment.objects.filter(processor_id=charge.processor_id).count() == 1


def test_returning_after_a_declined_card_keeps_the_cart(client, cart, fake_gateway):
    charge = fake_gateway.charge(650, cart.pk, status="requires_payment_method")

    response = back_from_stripe(client, cart, charge)

    assert response["Location"] == CHECKOUT
    assert "didn't go through" in [str(m) for m in get_messages(response.wsgi_request)][0]
    assert Order.all_objects.get(pk=cart.pk).status == Order.Status.CART


def test_returning_when_the_slot_filled_refunds_and_explains(client, cart, fake_gateway):
    charge = fake_gateway.charge(650, cart.pk)

    OrderFactory.create_batch(2, pickup_time=cart.pickup_time)

    response = back_from_stripe(client, cart, charge)

    assert response["Location"] == CHECKOUT
    message = [str(m) for m in get_messages(response.wsgi_request)][0]
    assert "pickup time" in message and "refunded $6.50" in message
    assert fake_gateway.refunds == [(charge.processor_id, 650)]
