from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.models import PointsTransaction
from accounts.tests.factories import UserFactory, VerifiedCustomerFactory
from menu.tests.factories import AddInCategoryFactory, AddInFactory, RewardItemFactory, make_item
from orders.models import Order
from orders.tests.factories import CartFactory
from orders.tests.test_slots import at
from payments.tests.factories import GiftCardFactory

HTMX = {"HX-Request": "true"}
REWARDS = reverse("orders:checkout_rewards")


def apply_url(line):
    return reverse("orders:checkout_reward_apply", args=[line.pk])


def remove_url(line):
    return reverse("orders:checkout_reward_remove", args=[line.pk])


@pytest.fixture(autouse=True)
def _no_stripe_keys(settings):
    settings.STRIPE_SECRET_KEY = settings.STRIPE_PUBLISHABLE_KEY = ""


@pytest.fixture
def cart(shop, client):
    """A logged-in customer with 60 points; their cart has one $4.00 drink with 2 vanilla pumps and a $20 gift card.

    "Free Drink" (50 pts) fits it; "Big Reward" (100 pts) does too but costs more than they have.
    """
    user = VerifiedCustomerFactory()
    user.rewards_account.add_points(60, PointsTransaction.Kind.ADJUST)
    flavors = AddInCategoryFactory(name="Flavors")
    drink = make_item(prices=["4.00"], name="Cream Soda")
    drink.allowed_add_in_categories.add(flavors)
    card = GiftCardFactory(balance=Decimal("20.00"), owner=user.rewards_account)
    cart = CartFactory(placed_by=user, pickup_time=at(14, 30), gift_card=card)
    cart.add_item(drink.item_sizes.get(), add_ins={AddInFactory(category=flavors, name="Vanilla"): 2})
    RewardItemFactory(name="Free Drink", categories=[drink.category], points_cost=50)
    RewardItemFactory(name="Big Reward", categories=[drink.category], points_cost=100)
    client.force_login(user)
    return cart


def free_drink():
    from menu.models import RewardItem

    return RewardItem.objects.get(name="Free Drink")


def test_reward_pages_need_a_customer_login(cart, client):
    line = cart.items.get()
    client.logout()
    for response in (client.get(REWARDS), client.post(apply_url(line)), client.post(remove_url(line))):
        assert response.status_code == 302 and "/accounts/login/" in response.url


def test_another_customer_s_cart_line_is_a_404(cart, client):
    client.force_login(VerifiedCustomerFactory())
    line = cart.items.get()
    assert client.post(apply_url(line), {"reward": free_drink().pk}).status_code == 404
    assert client.post(remove_url(line)).status_code == 404
    line.refresh_from_db()
    assert line.reward_item is None


def test_checkout_offers_affordable_rewards_and_shows_how_far_off_the_rest_are(cart, client):
    response = client.get(reverse("orders:checkout"))

    content = response.content.decode()
    assert "You have <strong>60</strong> points" in content
    assert "Use Free Drink · 50 pts" in content
    assert "Big Reward · 40 more pts" in content


def test_applying_a_reward_over_htmx_returns_the_rewards_section_and_updates_the_totals(cart, client):
    line = cart.items.get()

    response = client.post(apply_url(line), {"reward": free_drink().pk}, headers=HTMX)

    assert response.status_code == 200
    assert response.templates[0].name == "orders/_checkout_rewards.html"
    assert "rewards-changed" in response.headers["HX-Trigger"]
    assert 'data-testid="applied-reward"' in response.content.decode()
    summary = client.get(reverse("orders:checkout_summary"), headers=HTMX).content.decode()
    assert "Rewards discount" in summary and "−$5.00" in summary  # $4.00 drink + 2 × $0.50 vanilla
    cart_html = client.get(reverse("orders:cart"), headers={**HTMX, "HX-Current-URL": "/checkout/"}).content.decode()
    assert "(free)" in cart_html and "Free Drink · 50 pts" in cart_html


def test_a_reward_the_customer_can_t_afford_shows_an_error(cart, client):
    from menu.models import RewardItem

    big = RewardItem.objects.get(name="Big Reward")

    response = client.post(apply_url(cart.items.get()), {"reward": big.pk}, headers=HTMX)

    assert "needs 40 more points" in response.content.decode()
    assert "HX-Trigger" not in response.headers
    assert cart.points_applied() == 0


def test_removing_a_reward_over_htmx(cart, client):
    line = cart.items.get()
    line.apply_reward(free_drink(), line.order.placed_by.rewards_account, line.order.placed_by)

    response = client.post(remove_url(line), headers=HTMX)

    assert "Use Free Drink · 50 pts" in response.content.decode()
    assert cart.calculate_discount() == Decimal("0.00")


def test_an_unverified_customer_is_told_to_verify_before_using_rewards(shop, client):
    user = UserFactory()
    CartFactory(placed_by=user)
    client.force_login(user)

    assert "Verify your phone to use rewards." in client.get(REWARDS).content.decode()


def test_the_receipt_shows_the_reward_and_free_add_ins(cart, client):
    line = cart.items.get()
    line.apply_reward(free_drink(), line.order.placed_by.rewards_account, line.order.placed_by)
    client.post(reverse("orders:checkout_place"), {"order": cart.pk})
    assert Order.objects.get(pk=cart.pk).status == Order.Status.PLACED

    content = client.get(reverse("orders:order_detail", args=[cart.pk])).content.decode()

    assert 'data-testid="free-add-in">(free)' in content
    assert "Free Drink · 50 pts · −$5.00" in content
    assert "Rewards discount" in content
