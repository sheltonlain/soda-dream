import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.models import RewardsAccount
from accounts.services import create_rewards_account, find_rewards_account
from accounts.tests.factories import RewardsAccountFactory

pytestmark = pytest.mark.django_db


def test_staff_find_an_account_by_phone_or_create_one_with_no_user(employee, customer):
    existing = RewardsAccountFactory(phone="8065551234", points_balance=40)

    assert find_rewards_account("(806) 555-1234", by=employee) == existing  # any formatting
    assert find_rewards_account("806-555-9999", by=employee) is None

    created = create_rewards_account("806.555.9999", by=employee)
    assert (created.phone, created.user, created.points_balance) == ("8065559999", None, 0)
    with pytest.raises(ValidationError, match="already"):
        create_rewards_account("8065551234", by=employee)  # one account per phone
    with pytest.raises(ValidationError):
        find_rewards_account("555-12", by=employee)

    with pytest.raises(PermissionDenied):
        find_rewards_account("8065551234", by=customer)
    with pytest.raises(PermissionDenied):
        create_rewards_account("8065550000", by=customer)
    assert RewardsAccount.objects.count() == 2


def test_a_walk_in_account_keeps_a_name_until_an_online_account_takes_over(employee, customer):
    from accounts.tests.factories import VerifiedCustomerFactory

    account = create_rewards_account("8065551234", by=employee, name="  Jordan  ")
    assert (account.name, account.display_name) == ("Jordan", "Jordan")
    assert create_rewards_account("8065554321", by=employee).display_name == ""

    account.set_name("Jordan Lee", by=employee)
    account.refresh_from_db()
    assert account.name == "Jordan Lee"
    with pytest.raises(PermissionDenied):
        account.set_name("Someone Else", by=customer)
    with pytest.raises(ValidationError):
        account.set_name("x" * 81, by=employee)

    online = VerifiedCustomerFactory(first_name="Casey", last_name="Customer").rewards_account
    online.name = "Old walk-in name"
    assert online.display_name == "Casey Customer"  # the online account's name wins once linked
