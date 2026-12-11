from datetime import time
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils.html import escape

from orders.models import Order, SlotOverride, StoreSettings
from orders.tests import test_checkout_views
from orders.tests.factories import OrderFactory
from orders.tests.test_checkout_views import CHECKOUT, days
from orders.tests.test_slots import TODAY, at

pytestmark = pytest.mark.django_db

OVERRIDES = reverse("orders:manage_slot_overrides")
CREATE = reverse("orders:manage_slot_override_create")
PAUSE = reverse("orders:manage_pause_online_orders")
SETTINGS = reverse("orders:manage_settings")


shopper = test_checkout_views.shopper  # a verified customer with a cart, logged in


def override_data(**changes):
    data = {"date": TODAY.isoformat(), "start_time": "15:00", "end_time": "15:30", "max_orders": "1", "reason": "Rush"}
    return data | changes


# --- Access ----------------------------------------------------------------------------------------------


@pytest.fixture
def an_override(db):
    return SlotOverride.objects.create(date=TODAY, start_time=time(15), end_time=time(16), max_orders=0, reason="x")


def manage_urls(override):
    return [OVERRIDES, CREATE, SETTINGS, reverse("orders:manage_slot_override_delete", args=[override.pk])]


def test_logged_out_manage_slot_pages_redirect_to_login(client, an_override):
    for url in [*manage_urls(an_override), PAUSE]:
        response = client.get(url)
        assert response.status_code == 302, url
        assert response["Location"].startswith(reverse("accounts:login")), url


@pytest.mark.parametrize("who", ["customer", "employee"])
def test_non_admins_get_403_and_cannot_pause(client, request, an_override, shop, who):
    client.force_login(request.getfixturevalue(who))

    for url in manage_urls(an_override):
        assert client.get(url).status_code == 403, url
    assert client.post(PAUSE).status_code == 403
    assert client.post(CREATE, override_data(start_time="14:00", end_time="14:30")).status_code == 403
    assert list(SlotOverride.objects.all()) == [an_override]


def test_admin_can_open_every_manage_slot_page(client, admin_user, an_override, shop):
    client.force_login(admin_user)

    for url in manage_urls(an_override):
        assert client.get(url).status_code == 200, url


# --- Slot overrides --------------------------------------------------------------------------------------


def test_creating_an_override_records_the_admin_and_keeps_existing_bookings(client, admin_user, shop):
    booked = OrderFactory(pickup_time=at(15, 0), status=Order.Status.PLACED)
    client.force_login(admin_user)

    response = client.post(CREATE, override_data(max_orders="0", reason="Staff meeting"), follow=True)

    override = SlotOverride.objects.get()
    assert (override.start_time, override.end_time, override.max_orders) == (time(15), time(15, 30), 0)
    assert override.created_by == admin_user
    assert "1 order already booked in that window is kept." in response.content.decode()
    booked.refresh_from_db()
    assert (booked.status, booked.pickup_time) == (Order.Status.PLACED, at(15, 0))


def test_overlapping_override_is_rejected_on_the_manage_page(client, admin_user, an_override):
    client.force_login(admin_user)

    response = client.post(CREATE, override_data(start_time="15:45", end_time="16:30"))

    assert response.status_code == 200
    assert escape("This overlaps another override on the same date.") in response.content.decode()
    assert SlotOverride.objects.count() == 1


def test_overlapping_override_is_rejected_in_django_admin(client, admin_user, an_override):
    client.force_login(admin_user)
    data = override_data(start_time="15:45", end_time="16:30")

    response = client.post(reverse("admin:orders_slotoverride_add"), data)

    assert response.status_code == 200
    assert "This overlaps another override on the same date." in response.content.decode()
    assert SlotOverride.objects.count() == 1
    # A window that doesn't overlap is saved, with the admin recorded.
    client.post(reverse("admin:orders_slotoverride_add"), data | {"start_time": "16:00"})
    assert SlotOverride.objects.get(start_time=time(16)).created_by == admin_user


def test_deleting_an_override_reopens_its_window(client, admin_user, an_override):
    client.force_login(admin_user)

    response = client.post(reverse("orders:manage_slot_override_delete", args=[an_override.pk]))

    assert response.status_code == 302
    assert not SlotOverride.objects.exists()


def test_pause_button_closes_today_at_checkout_and_keeps_bookings(client, admin_user, shopper):
    booked = OrderFactory(pickup_time=at(15, 0), status=Order.Status.PLACED)
    customer = shopper.placed_by
    assert "Today" in days(client.get(CHECKOUT))

    client.force_login(admin_user)
    paused = client.post(PAUSE, follow=True)
    client.force_login(customer)
    checkout = client.get(CHECKOUT)

    page = paused.content.decode()
    assert "Online orders are paused until 4:00 PM today. 1 order already booked in that window is kept." in page
    assert "Online orders are closed right now" in page
    assert "Today" not in days(checkout)
    assert "Tomorrow" in days(checkout)
    assert "No more pickup times today." in checkout.content.decode()
    booked.refresh_from_db()
    assert booked.status == Order.Status.PLACED


def test_pause_after_closing_shows_a_message_and_creates_nothing(client, admin_user, shop, clock):
    clock.now = at(16, 5)
    client.force_login(admin_user)

    response = client.post(PAUSE, follow=True)

    assert escape("Online ordering is already closed for the rest of today.") in response.content.decode()
    assert not SlotOverride.objects.exists()


def test_pause_requires_post(client, admin_user, shop):
    client.force_login(admin_user)

    assert client.get(PAUSE).status_code == 405


# --- Store settings --------------------------------------------------------------------------------------


def test_settings_change_applies_to_new_orders_only(client, admin_user, shopper):
    placed = OrderFactory(status=Order.Status.PLACED, subtotal=Decimal("10.00"), tax=Decimal("0.83"))
    client.force_login(admin_user)

    response = client.post(
        SETTINGS,
        {"tax_rate": "0.1", "min_lead_minutes": "30", "upcoming_window_minutes": "45", "default_slot_capacity": "6"},
    )

    assert response.status_code == 302
    row = StoreSettings.load()
    assert (row.tax_rate, row.min_lead_minutes, row.upcoming_window_minutes, row.default_slot_capacity) == (
        Decimal("0.1"),
        30,
        45,
        6,
    )
    placed.refresh_from_db()
    assert placed.tax == Decimal("0.83")  # snapshotted receipt unchanged
    assert shopper.calculate_totals().tax == Decimal("0.63")  # the cart ($6.30) uses the new 10%


def test_settings_reject_out_of_range_values(client, admin_user, shop):
    client.force_login(admin_user)

    response = client.post(
        SETTINGS,
        {"tax_rate": "0.5", "min_lead_minutes": "15", "upcoming_window_minutes": "30", "default_slot_capacity": "4"},
    )

    assert response.status_code == 200
    assert StoreSettings.load().tax_rate == Decimal("0.0825")
