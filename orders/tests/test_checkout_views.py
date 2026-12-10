from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.tests.factories import VerifiedCustomerFactory
from menu.tests.factories import make_item
from orders.models import Order, SlotOverride, StoreHours, StoreSettings
from orders.tests.factories import CartFactory, OrderFactory, OrderItemFactory
from orders.tests.test_slots import TODAY, at

HTMX = {"HX-Request": "true"}
TOMORROW = TODAY + timedelta(days=1)


def tomorrow_at(hour, minute=0):
    return at(hour, minute) + timedelta(days=1)


def days(response):
    """{'Today': ['2:30 PM', ...], 'Tomorrow': [...]} from the pickup section."""
    return {
        day["label"]: [timezone.localtime(r["slot"].start).strftime("%H:%M") for r in day["rows"]]
        for day in response.context["slot_days"]
    }


CHECKOUT = reverse("orders:checkout")
PICKUP = reverse("orders:checkout_pickup")
SUMMARY = reverse("orders:checkout_summary")


@pytest.fixture
def clock(monkeypatch):
    """Freeze 'now' for the slot code and views. Starts at 14:07 today; set clock.now to move it."""

    class Clock:
        now = at(14, 7)

    def fake_now():
        return Clock.now

    monkeypatch.setattr("orders.slots.local_now", fake_now)
    monkeypatch.setattr("orders.views.local_now", fake_now)
    return Clock


@pytest.fixture
def shop(db, clock):
    """Open 14:00–16:00 today and 07:00–21:00 tomorrow, 2 orders per slot."""
    StoreSettings.objects.create(min_lead_minutes=15)
    StoreHours.objects.create(
        day_of_week=TODAY.weekday(), open_time=time(14), close_time=time(16), max_orders_per_slot=2
    )
    tomorrow = (TODAY.weekday() + 1) % 7
    StoreHours.objects.create(day_of_week=tomorrow, open_time=time(7), close_time=time(21), max_orders_per_slot=2)


@pytest.fixture
def shopper(shop, client):
    """A verified customer with one $3.15 × 2 line in their cart, logged in."""
    user = VerifiedCustomerFactory()
    cart = CartFactory(placed_by=user)
    OrderItemFactory(order=cart, item_size=make_item(prices=["3.15"]).item_sizes.get(), quantity=2)
    client.force_login(user)
    return cart


# --- Access ----------------------------------------------------------------------------------


@pytest.mark.parametrize("url", [CHECKOUT, SUMMARY])
def test_logged_out_checkout_redirects_to_login(client, db, url):
    response = client.get(url)

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


@pytest.mark.parametrize("url", [CHECKOUT, SUMMARY])
def test_staff_get_403_on_checkout(client, employee, url):
    client.force_login(employee)

    assert client.get(url).status_code == 403


# --- Page and slots --------------------------------------------------------------------------


def test_checkout_shows_cart_slots_and_totals(client, shopper):
    OrderFactory(pickup_time=at(14, 45))  # 14:45 has 1 left

    response = client.get(CHECKOUT)

    content = response.content.decode()
    assert response.status_code == 200
    assert days(response)["Today"] == ["14:30", "14:45", "15:00", "15:15", "15:30", "15:45"]  # 14:15 is inside the lead
    assert days(response)["Tomorrow"][:2] == ["07:00", "07:15"]
    assert "1 left" in content
    assert "$6.30" in content and "$0.52" in content and "$6.82" in content
    assert "Tax (8.25%)" in content
    assert response.context["blocker"] == "Choose a pickup time."


def test_picking_a_slot_saves_it_on_the_cart_and_triggers_a_summary_refresh(client, shopper):
    response = client.post(PICKUP, {"pickup": at(15, 0).isoformat()}, headers=HTMX)

    shopper.refresh_from_db()
    assert shopper.pickup_time == at(15, 0)
    assert response.templates[0].name == "orders/_checkout_pickup.html"
    assert "checkout-changed" in response["HX-Trigger"]
    assert client.get(SUMMARY, headers=HTMX).context["blocker"] is None


def test_picking_a_full_or_past_slot_is_rejected(client, shopper):
    OrderFactory(pickup_time=at(15, 0))
    OrderFactory(pickup_time=at(15, 0))

    for pickup in [at(15, 0), at(14, 15), "not-a-time"]:
        response = client.post(PICKUP, {"pickup": str(pickup)}, headers=HTMX)
        assert response.context["pickup_error"]

    shopper.refresh_from_db()
    assert shopper.pickup_time is None


def test_a_saved_slot_that_filled_up_is_cleared_with_a_message(client, shopper):
    shopper.pickup_time = at(15, 0)
    shopper.save()
    OrderFactory(pickup_time=at(15, 0))
    OrderFactory(pickup_time=at(15, 0))

    response = client.get(CHECKOUT)

    shopper.refresh_from_db()
    assert shopper.pickup_time is None
    assert "Your pickup time today 3:00 PM is no longer available" in response.content.decode()


def test_a_saved_slot_that_passed_the_lead_time_is_cleared(client, shopper, clock):
    shopper.pickup_time = at(14, 30)
    shopper.save()
    clock.now = at(14, 20)

    client.get(CHECKOUT)

    shopper.refresh_from_db()
    assert shopper.pickup_time is None


def test_after_hours_offers_tomorrow_from_opening(client, shopper, clock):
    clock.now = at(15, 50)  # last slot 15:45 is inside the lead time

    response = client.get(CHECKOUT)

    assert list(days(response)) == ["Tomorrow"]
    assert days(response)["Tomorrow"][0] == "07:00"
    assert response.context["blocker"] == "Choose a pickup time."


def test_a_closing_override_for_today_leaves_tomorrow_open(client, shopper):
    SlotOverride.objects.create(date=TODAY, start_time=time(14), end_time=time(16), max_orders=0, reason="Paused")

    assert list(days(client.get(CHECKOUT))) == ["Tomorrow"]


def test_with_no_times_today_or_tomorrow_checkout_shows_when_ordering_reopens(client, shopper, clock):
    SlotOverride.objects.create(date=TOMORROW, start_time=time(7), end_time=time(21), max_orders=0, reason="Closed")
    clock.now = at(15, 50)

    response = client.get(CHECKOUT)

    content = response.content.decode()
    assert "No pickup times are left today or tomorrow" in content
    # Only today's weekday is open after tomorrow, so it reopens a week from today.
    assert f"reopens {TODAY.strftime('%A')} at 2:00 PM" in content
    assert response.context["blocker"] == "No pickup times are left today or tomorrow."


def test_picking_a_slot_tomorrow_saves_it_and_names_the_day(client, shopper):
    client.post(PICKUP, {"pickup": tomorrow_at(7).isoformat()}, headers=HTMX)

    shopper.refresh_from_db()
    assert shopper.pickup_time == tomorrow_at(7)
    assert "pick up tomorrow 7:00 AM" in client.get(SUMMARY, headers=HTMX).content.decode()


def test_a_saved_slot_for_tomorrow_stays_valid_late_tonight(client, shopper, clock):
    shopper.pickup_time = tomorrow_at(7)
    shopper.save()
    clock.now = at(23, 30)

    client.get(CHECKOUT)

    shopper.refresh_from_db()
    assert shopper.pickup_time == tomorrow_at(7)


# --- Proceeding ------------------------------------------------------------------------------


def test_unverified_customers_can_view_but_not_proceed(client, shop, customer):
    cart = CartFactory(placed_by=customer, pickup_time=at(15, 0))
    OrderItemFactory(order=cart)
    client.force_login(customer)

    response = client.get(CHECKOUT)

    assert response.status_code == 200
    assert response.context["blocker"] == "Verify your phone to check out."
    assert reverse("accounts:verify_phone") in response.content.decode()


def test_sold_out_lines_block_checkout(client, shopper):
    item = shopper.items.get().item_size.item
    item.is_sold_out = True
    item.save()

    assert client.get(CHECKOUT).context["blocker"] == "Remove or edit sold-out items to check out."


def test_empty_cart_blocks_checkout(client, shop, db):
    client.force_login(VerifiedCustomerFactory())

    assert client.get(CHECKOUT).context["blocker"] == "Your cart is empty."


# --- HTMX ------------------------------------------------------------------------------------


def test_summary_returns_only_the_partial(client, shopper):
    response = client.get(SUMMARY, headers=HTMX)

    assert [t.name for t in response.templates][0] == "orders/_checkout_summary.html"
    assert b"<html" not in response.content


def test_cart_changes_on_checkout_refresh_totals_and_hide_the_cart_footer(client, shopper):
    line = shopper.items.get()
    headers = {**HTMX, "HX-Current-URL": f"http://testserver{CHECKOUT}"}

    response = client.post(reverse("orders:cart_line_quantity", args=[line.pk]), {"quantity": 3}, headers=headers)

    assert "checkout-changed" in response["HX-Trigger"]
    assert response.context["on_checkout"] is True
    assert b"Keep browsing" not in response.content
    assert client.get(SUMMARY, headers=HTMX).context["totals"].subtotal == 3 * shopper.items.get().price_each()


def test_cart_page_links_to_checkout(client, shopper):
    assert CHECKOUT.encode() in client.get(reverse("orders:cart")).content


def test_carts_with_a_pickup_time_do_not_hold_a_slot(client, shopper):
    other = CartFactory(pickup_time=at(15, 0))
    CartFactory(pickup_time=at(15, 0))

    assert other.status == Order.Status.CART
    assert "15:00" in days(client.get(CHECKOUT))["Today"]


# --- Store note and "Show more" ----------------------------------------------------------------


def note(response):
    return response.context["store_note"]


def test_no_note_while_open_with_times_left_today(client, shopper):
    assert note(client.get(CHECKOUT)) is None


def test_after_closing_the_note_says_closed_and_offers_tomorrow(client, shopper, clock):
    clock.now = at(16, 30)

    response = client.get(CHECKOUT)

    assert note(response) == "The store is closed right now. You can place an order for pickup tomorrow."
    assert b'data-testid="store-note"' in response.content


def test_no_note_before_opening_while_today_is_still_bookable(client, shopper, clock):
    clock.now = at(9, 0)

    response = client.get(CHECKOUT)

    assert note(response) is None
    assert days(response)["Today"][0] == "14:00"


def test_no_closed_note_when_an_override_keeps_today_open_late(client, shopper, clock):
    SlotOverride.objects.create(date=TODAY, start_time=time(22, 30), end_time=time(23, 45), max_orders=4, reason="Late")
    clock.now = at(22, 19)  # regular hours ended at 16:00

    response = client.get(CHECKOUT)

    assert note(response) is None
    assert days(response)["Today"][0] == "22:45"


def test_open_but_no_times_left_today_says_so(client, shopper, clock):
    clock.now = at(15, 50)  # still open, but 15:45 is inside the lead time

    assert note(client.get(CHECKOUT)) == "No more pickup times today. You can place an order for pickup tomorrow."


def shown(day):
    return [row for row in day["rows"] if not row["hidden"]]


def test_each_day_shows_four_rows_of_four_and_hides_the_rest_behind_show_more(client, shopper, clock):
    clock.now = at(16, 30)  # tomorrow 07:00–21:00 = 56 slots

    response = client.get(CHECKOUT)

    tomorrow = response.context["slot_days"][0]
    assert len(shown(tomorrow)) == 16 and tomorrow["hidden_count"] == 40
    assert "(40 more)" in response.content.decode()


def test_a_chosen_time_further_down_shows_the_whole_day(client, shopper, clock):
    clock.now = at(16, 30)
    shopper.pickup_time = tomorrow_at(12)  # 21st slot of the day, past the first 16
    shopper.save()

    tomorrow = client.get(CHECKOUT).context["slot_days"][0]

    assert len(shown(tomorrow)) == 56
    assert tomorrow["hidden_count"] == 0


def test_a_day_with_few_times_has_no_show_more(client, shopper):
    today = client.get(CHECKOUT).context["slot_days"][0]

    assert today["label"] == "Today" and len(today["rows"]) == 6 and today["hidden_count"] == 0
