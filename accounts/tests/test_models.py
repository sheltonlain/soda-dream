import pytest
from django.core.exceptions import ValidationError

from accounts.models import PointsTransaction, User, normalize_phone
from accounts.tests.factories import RewardsAccountFactory, UserFactory, VerifiedCustomerFactory


@pytest.mark.django_db
def test_is_staff_follows_role_on_save():
    user = UserFactory(role=User.Role.CUSTOMER, is_staff=True)
    user.refresh_from_db()
    assert user.is_staff is False

    user.role = User.Role.ADMIN
    user.save()
    user.refresh_from_db()
    assert user.is_staff is True

    user.role = User.Role.EMPLOYEE
    user.save()
    user.refresh_from_db()
    assert user.is_staff is False


@pytest.mark.django_db
def test_add_points_updates_balance_and_ledger_together(employee):
    account = RewardsAccountFactory(points_balance=10)

    entry = account.add_points(-4, PointsTransaction.Kind.REDEEM, created_by=employee)

    account.refresh_from_db()
    assert account.points_balance == 6
    assert (entry.points, entry.kind, entry.created_by) == (-4, "redeem", employee)
    assert list(account.points_transactions.all()) == [entry]


@pytest.mark.parametrize("raw", ["(806) 555-0123", "806.555.0123", "+1 806 555 0123", "8065550123"])
def test_normalize_phone_accepts_common_formats(raw):
    assert normalize_phone(raw) == "8065550123"


@pytest.mark.parametrize("raw", ["", "555-0123", "2 806 555 0123", "80655501234"])
def test_normalize_phone_rejects_bad_numbers(raw):
    with pytest.raises(ValidationError):
        normalize_phone(raw)


@pytest.mark.django_db
def test_points_history_is_visible_only_to_its_owner_and_staff(employee):
    me = VerifiedCustomerFactory()
    mine = me.rewards_account.add_points(10, PointsTransaction.Kind.ADJUST)
    VerifiedCustomerFactory().rewards_account.add_points(20, PointsTransaction.Kind.ADJUST)
    RewardsAccountFactory().add_points(30, PointsTransaction.Kind.ADJUST)  # a walk-in

    assert list(PointsTransaction.objects.visible_to(me)) == [mine]
    assert PointsTransaction.objects.visible_to(employee).count() == 3
    assert not PointsTransaction.objects.visible_to(UserFactory()).exists()  # not verified: no rewards account yet
