import pytest
from django.core.exceptions import ValidationError

from menu.tests.factories import AddInCategoryFactory, AddInFactory, make_item


@pytest.fixture
def byo(db):
    """A Build Your Own drink: exactly one base, any flavors. Creams exist but aren't allowed."""
    bases = AddInCategoryFactory(name="Bases", min_choices=1, max_choices=1)
    flavors = AddInCategoryFactory(name="Flavors", min_choices=0, max_choices=None)
    creams = AddInCategoryFactory(name="Creams")
    item = make_item(name="Build Your Own Soda")
    item.allowed_add_in_categories.set([bases, flavors])
    return {
        "item": item,
        "cola": AddInFactory(category=bases, name="Cola"),
        "lemon_lime": AddInFactory(category=bases, name="Lemon-Lime"),
        "vanilla": AddInFactory(category=flavors, name="Vanilla"),
        "cherry": AddInFactory(category=flavors, name="Cherry"),
        "peach": AddInFactory(category=flavors, name="Peach", is_sold_out=True),
        "coconut_cream": AddInFactory(category=creams, name="Coconut Cream"),
    }


def test_one_base_and_any_flavors_is_accepted(byo):
    byo["item"].validate_add_ins({byo["cola"]: 1, byo["vanilla"]: 3, byo["cherry"]: 1})


@pytest.mark.parametrize(
    "picks",
    [
        pytest.param({"vanilla": 1}, id="no base"),
        pytest.param({"cola": 1, "lemon_lime": 1}, id="two bases"),
        pytest.param({"cola": 2}, id="double base"),
        pytest.param({"cola": 1, "coconut_cream": 1}, id="category not allowed"),
        pytest.param({"cola": 1, "peach": 1}, id="sold-out add-in"),
    ],
)
def test_invalid_add_ins_are_rejected(byo, picks):
    with pytest.raises(ValidationError):
        byo["item"].validate_add_ins({byo[name]: qty for name, qty in picks.items()})


def test_archived_add_ins_and_categories_are_rejected(byo):
    byo["vanilla"].is_active = False
    byo["vanilla"].save()
    with pytest.raises(ValidationError):
        byo["item"].validate_add_ins({byo["cola"]: 1, byo["vanilla"]: 1})

    byo["cola"].category.is_active = False  # archiving Bases removes it from the item
    byo["cola"].category.save()
    with pytest.raises(ValidationError):
        byo["item"].validate_add_ins({byo["cola"]: 1})


def test_more_than_six_units_of_one_add_in_is_rejected(byo):
    byo["item"].validate_add_ins({byo["cola"]: 1, byo["vanilla"]: 6})
    with pytest.raises(ValidationError):
        byo["item"].validate_add_ins({byo["cola"]: 1, byo["vanilla"]: 7})


def test_add_in_category_max_below_min_is_invalid(db):
    with pytest.raises(ValidationError):
        AddInCategoryFactory.build(name="Bad", min_choices=2, max_choices=1).full_clean()
