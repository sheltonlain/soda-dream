import pytest

from accounts import sms
from accounts.tests.factories import AdminFactory, EmployeeFactory, UserFactory


@pytest.fixture(autouse=True)
def _test_settings(settings):
    # Collect SMS in memory, and hash passwords and phone codes quickly.
    settings.SMS_BACKEND = "locmem"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    sms.outbox.clear()


@pytest.fixture
def customer(db):
    return UserFactory()


@pytest.fixture
def employee(db):
    return EmployeeFactory()


@pytest.fixture
def admin_user(db):
    return AdminFactory()
