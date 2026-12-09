import pytest

from accounts.models import User
from accounts.tests.factories import UserFactory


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
