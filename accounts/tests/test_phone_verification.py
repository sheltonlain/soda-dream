import re
from datetime import timedelta

import pytest
from django.utils import timezone

from accounts import sms
from accounts.models import RewardsAccount
from accounts.services import PhoneVerificationError, send_phone_code, verify_phone
from accounts.tests.factories import RewardsAccountFactory, UserFactory


def last_code():
    return re.search(r"\b(\d{6})\b", sms.outbox[-1].body).group(1)


@pytest.mark.django_db
def test_verifying_links_to_existing_walk_in_account_and_keeps_its_points():
    walk_in = RewardsAccountFactory(phone="8065550123", points_balance=40)
    user = UserFactory(phone="8065550123")
    send_phone_code(user)

    verify_phone(user, last_code())

    user.refresh_from_db()
    walk_in.refresh_from_db()
    assert user.is_phone_verified
    assert walk_in.user == user
    assert walk_in.points_balance == 40


@pytest.mark.django_db
def test_verifying_creates_a_rewards_account_when_none_exists():
    user = UserFactory(phone="8065550124")
    send_phone_code(user)

    account = verify_phone(user, last_code())

    assert account.phone == "8065550124"
    assert account.user == user
    assert account.points_balance == 0
    assert RewardsAccount.objects.count() == 1


@pytest.mark.django_db
def test_account_linked_to_another_user_cannot_be_claimed():
    owner = UserFactory()
    taken = RewardsAccountFactory(phone="8065550125", user=owner, points_balance=99)
    user = UserFactory(phone="8065550125")
    send_phone_code(user)

    with pytest.raises(PhoneVerificationError, match="ask staff"):
        verify_phone(user, last_code())

    user.refresh_from_db()
    taken.refresh_from_db()
    assert not user.is_phone_verified
    assert taken.user == owner


@pytest.mark.django_db
def test_five_wrong_codes_lock_out_even_the_right_code():
    user = UserFactory(phone="8065550126")
    send_phone_code(user)
    code = last_code()
    wrong = "000000" if code != "000000" else "111111"

    for _ in range(5):
        with pytest.raises(PhoneVerificationError):
            verify_phone(user, wrong)

    with pytest.raises(PhoneVerificationError, match="new code"):
        verify_phone(user, code)
    user.refresh_from_db()
    assert user.phone_code_attempts == 5
    assert not user.is_phone_verified


@pytest.fixture
def clock(monkeypatch):
    """Jump time forward from now: `clock(minutes=10)`."""

    def advance(**delta):
        later = timezone.now() + timedelta(**delta)
        monkeypatch.setattr(timezone, "now", lambda: later)

    return advance


@pytest.mark.django_db
def test_code_stops_working_after_ten_minutes(clock):
    user = UserFactory(phone="8065550127")
    send_phone_code(user)
    code = last_code()

    clock(minutes=10)

    with pytest.raises(PhoneVerificationError, match="expired"):
        verify_phone(user, code)
    user.refresh_from_db()
    assert not user.is_phone_verified


@pytest.mark.django_db
def test_wrong_code_reports_tries_left_and_right_code_still_works_before_the_limit():
    user = UserFactory(phone="8065550128")
    send_phone_code(user)
    code = last_code()

    with pytest.raises(PhoneVerificationError, match="4 tries left"):
        verify_phone(user, "000000" if code != "000000" else "111111")
    verify_phone(user, code)

    user.refresh_from_db()
    assert user.is_phone_verified


@pytest.mark.django_db
def test_resend_waits_60_seconds_then_replaces_the_old_code(clock):
    user = UserFactory(phone="8065550129")
    send_phone_code(user)
    old_code = last_code()

    clock(seconds=30)
    with pytest.raises(PhoneVerificationError, match="wait"):
        send_phone_code(user)
    assert len(sms.outbox) == 1

    clock(seconds=31)  # 61 seconds after the first code
    send_phone_code(user)
    new_code = last_code()
    assert len(sms.outbox) == 2

    if new_code != old_code:  # 1-in-a-million chance the random codes match
        with pytest.raises(PhoneVerificationError):
            verify_phone(user, old_code)
    verify_phone(user, new_code)
    user.refresh_from_db()
    assert user.is_phone_verified
