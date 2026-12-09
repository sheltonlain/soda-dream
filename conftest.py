import pytest

from accounts.tests.factories import AdminFactory, EmployeeFactory, UserFactory


@pytest.fixture
def customer(db):
    return UserFactory()


@pytest.fixture
def employee(db):
    return EmployeeFactory()


@pytest.fixture
def admin_user(db):
    return AdminFactory()
