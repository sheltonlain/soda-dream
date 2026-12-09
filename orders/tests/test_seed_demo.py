import pytest
from django.core.management import call_command

from accounts.models import RewardsAccount, User
from menu.models import MenuCategory, MenuItem, MenuItemSize
from menu.queries import menu_items
from orders.models import Order


@pytest.mark.django_db
def test_seed_demo_builds_a_browsable_menu_and_is_safe_to_rerun():
    call_command("seed_demo")
    counts = (MenuCategory.objects.count(), MenuItem.objects.count(), MenuItemSize.objects.count())

    assert MenuCategory.objects.filter(name="Build Your Own").exists()
    assert menu_items().count() > 12  # enough for a second page
    assert MenuItem.objects.filter(is_sold_out=True).exists()

    call_command("seed_demo")
    assert (MenuCategory.objects.count(), MenuItem.objects.count(), MenuItemSize.objects.count()) == counts

    call_command("seed_demo", reset=True)
    assert (MenuCategory.objects.count(), MenuItem.objects.count(), MenuItemSize.objects.count()) == counts


@pytest.mark.django_db
def test_seed_demo_creates_logins_and_a_walk_in_rewards_account(settings):
    settings.DEMO_PASSWORD = "demo-pass-123"
    call_command("seed_demo")
    call_command("seed_demo")  # rerun must not duplicate or double the points

    customer = User.objects.get(username="customer")
    assert customer.check_password("demo-pass-123")
    assert customer.is_phone_verified
    assert customer.rewards_account.points_balance == 25
    assert User.objects.get(username="employee").role == User.Role.EMPLOYEE
    assert User.objects.get(username="admin").is_staff

    walk_in = RewardsAccount.objects.get(phone="8065550199")
    assert walk_in.user is None
    assert walk_in.points_balance == 60
    assert walk_in.points_transactions.count() == 1

    cart = Order.existing_cart(customer)
    assert cart.items.count() == 2

    call_command("seed_demo", reset=True)
    assert RewardsAccount.objects.count() == 2
    assert Order.all_objects.count() == 1
    assert User.objects.filter(username="customer").count() == 1


@pytest.mark.django_db
def test_seed_demo_skips_logins_without_a_demo_password(settings):
    settings.DEMO_PASSWORD = ""
    call_command("seed_demo")
    assert not User.objects.filter(username="customer").exists()
