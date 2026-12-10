import pytest
from django.urls import reverse

from accounts.models import PointsTransaction
from accounts.tests.factories import RewardsAccountFactory, UserFactory, VerifiedCustomerFactory
from menu.models import RewardItem
from menu.tests.factories import MenuCategoryFactory

URL = reverse("accounts:rewards")


@pytest.fixture
def rewards(db):
    treats = MenuCategoryFactory(name="Treats")
    cheap = RewardItem.objects.create(name="Free Treat", points_cost=25)
    pricey = RewardItem.objects.create(name="Free Large Drink", points_cost=100)
    archived = RewardItem.objects.create(name="Old Reward", points_cost=10, is_active=False)
    for reward in (cheap, pricey, archived):
        reward.eligible_categories.add(treats)
    return cheap, pricey


@pytest.mark.django_db
def test_rewards_page_requires_login(client):
    response = client.get(URL)
    assert response.status_code == 302
    assert reverse("accounts:login") in response.url


@pytest.mark.django_db
def test_staff_get_403_on_rewards_page(client, employee):
    client.force_login(employee)
    assert client.get(URL).status_code == 403


@pytest.mark.django_db
def test_rewards_page_shows_balance_affordable_rewards_progress_and_own_history(client, rewards):
    user = VerifiedCustomerFactory()
    user.rewards_account.add_points(40, PointsTransaction.Kind.ADJUST)
    RewardsAccountFactory().add_points(999, PointsTransaction.Kind.ADJUST)  # someone else's
    client.force_login(user)

    response = client.get(URL)

    assert response.status_code == 200
    assert response.context["balance"] == 40
    by_name = {r["item"].name: r for r in response.context["rewards"]}
    assert set(by_name) == {"Free Treat", "Free Large Drink"}  # archived rewards hidden
    assert by_name["Free Treat"]["affordable"]
    assert not by_name["Free Large Drink"]["affordable"]
    assert (by_name["Free Large Drink"]["needed"], by_name["Free Large Drink"]["percent"]) == (60, 40)
    assert [t.points for t in response.context["page_obj"]] == [40]
    assert b"60 more points to go" in response.content


@pytest.mark.django_db
def test_unverified_customer_sees_rewards_page_with_no_points(client, rewards):
    client.force_login(UserFactory())

    response = client.get(URL)

    assert response.status_code == 200
    assert response.context["balance"] == 0
    assert b"Verify your phone number to start earning points" in response.content


@pytest.mark.django_db
def test_navbar_shows_points_for_verified_customers_only(client):
    user = VerifiedCustomerFactory()
    user.rewards_account.add_points(42, PointsTransaction.Kind.ADJUST)
    client.force_login(user)
    assert b'data-testid="nav-points">42 pts' in client.get(reverse("menu:index")).content

    client.force_login(UserFactory())  # not verified: no rewards account yet
    assert b'data-testid="nav-points"' not in client.get(reverse("menu:index")).content


@pytest.mark.parametrize(("balance", "needed", "percent"), [(0, 50, 0), (20, 30, 40), (50, 0, 100), (80, 0, 100)])
def test_reward_item_progress(balance, needed, percent):
    reward = RewardItem(name="Free Drink", points_cost=50)
    assert reward.points_needed(balance) == needed
    assert reward.progress_percent(balance) == percent
