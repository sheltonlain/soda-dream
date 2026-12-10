import pytest

from menu.tests.factories import MenuCategoryFactory, MenuItemSizeFactory, RewardItemFactory, SizeFactory


@pytest.mark.django_db
def test_a_reward_fits_only_items_in_its_categories_in_its_size_while_active():
    drinks, treats = MenuCategoryFactory(name="Drinks"), MenuCategoryFactory(name="Treats")
    medium, large = SizeFactory(name="Medium"), SizeFactory(name="Large")
    medium_cola = MenuItemSizeFactory(item__name="Cola", item__category=drinks, size=medium)
    large_cola = MenuItemSizeFactory(item=medium_cola.item, size=large)
    cookie = MenuItemSizeFactory(item__name="Cookie", item__category=treats, size=SizeFactory(name="Regular"))

    any_size = RewardItemFactory(name="Free Drink", categories=[drinks])
    medium_only = RewardItemFactory(name="Free Medium Drink", categories=[drinks], size=medium)
    archived = RewardItemFactory(name="Old Reward", categories=[drinks], is_active=False)

    assert any_size.is_eligible_for(medium_cola)
    assert any_size.is_eligible_for(large_cola)
    assert not any_size.is_eligible_for(cookie)  # wrong category
    assert medium_only.is_eligible_for(medium_cola)
    assert not medium_only.is_eligible_for(large_cola)  # wrong size
    assert not archived.is_eligible_for(medium_cola)  # inactive
