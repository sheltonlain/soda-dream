import pytest
from django.core.management import call_command

from menu.models import MenuCategory, MenuItem, MenuItemSize
from menu.queries import menu_items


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
