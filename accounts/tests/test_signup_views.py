import re

import pytest
from django.urls import reverse

from accounts import sms
from accounts.models import RewardsAccount, User
from accounts.services import send_phone_code
from accounts.tests.factories import RewardsAccountFactory, UserFactory, VerifiedCustomerFactory

SIGNUP_URL = reverse("accounts:signup")
VERIFY_URL = reverse("accounts:verify_phone")
RESEND_URL = reverse("accounts:resend_code")
BANNER = 'id="verify-banner"'


def signup_data(**overrides):
    data = {
        "first_name": "Sam",
        "last_name": "Sipper",
        "email": "Sam@Example.com",
        "phone": "(806) 555-0142",
        "password1": "fizzy-drinks-42",
        "password2": "fizzy-drinks-42",
    }
    return data | overrides


def last_code():
    return re.search(r"\b(\d{6})\b", sms.outbox[-1].body).group(1)


@pytest.mark.django_db
def test_signup_creates_unverified_customer_logs_in_and_sends_code(client):
    response = client.post(SIGNUP_URL, signup_data())

    assert response.status_code == 302
    assert response.url == VERIFY_URL
    user = User.objects.get(email="sam@example.com")
    assert user.username == "sam@example.com"
    assert user.role == User.Role.CUSTOMER
    assert user.phone == "8065550142"
    assert not user.is_phone_verified
    assert user.phone_code_hash and last_code() not in user.phone_code_hash  # stored hashed
    assert sms.outbox[-1].to == "8065550142"
    assert client.get(reverse("menu:index")).context["user"] == user


@pytest.mark.django_db
def test_signup_rejects_duplicate_email_and_bad_phone(client):
    UserFactory(username="sam@example.com", email="sam@example.com")

    response = client.post(SIGNUP_URL, signup_data(phone="555-12"))

    assert response.status_code == 200
    assert "email" in response.context["form"].errors
    assert "phone" in response.context["form"].errors
    assert not sms.outbox


@pytest.mark.django_db
def test_signup_rejects_phone_already_linked_to_an_online_account(client):
    VerifiedCustomerFactory(phone="8065550142")

    response = client.post(SIGNUP_URL, signup_data())

    assert "ask staff" in response.context["form"].errors["phone"][0]
    assert 'id="phone-taken-modal"' in response.content.decode()


@pytest.mark.django_db
def test_other_phone_errors_do_not_open_the_modal(client):
    response = client.post(SIGNUP_URL, signup_data(phone="555-12"))

    assert "phone" in response.context["form"].errors
    assert 'id="phone-taken-modal"' not in response.content.decode()


@pytest.mark.django_db
def test_signup_allows_a_walk_in_phone_and_verifying_carries_points_over(client):
    walk_in = RewardsAccountFactory(phone="8065550142", points_balance=60)
    client.post(SIGNUP_URL, signup_data())

    response = client.post(VERIFY_URL, {"code": last_code()}, follow=True)

    walk_in.refresh_from_db()
    assert walk_in.user.email == "sam@example.com"
    assert response.redirect_chain[-1][0] == reverse("menu:index")
    assert "60 points" in response.content.decode()
    assert BANNER not in response.content.decode()


@pytest.mark.django_db
def test_wrong_code_shows_error_on_verify_page(client):
    client.post(SIGNUP_URL, signup_data())
    wrong = "000000" if last_code() != "000000" else "111111"

    response = client.post(VERIFY_URL, {"code": wrong})

    assert response.status_code == 200
    assert "4 tries left" in response.content.decode()
    assert not RewardsAccount.objects.exists()


@pytest.mark.django_db
def test_resend_too_soon_shows_wait_message(client, customer):
    customer.phone = "8065550142"
    customer.save()
    send_phone_code(customer)
    client.force_login(customer)

    response = client.post(RESEND_URL, follow=True)

    assert "Please wait" in response.content.decode()
    assert len(sms.outbox) == 1


@pytest.mark.django_db
def test_verify_pages_require_login(client):
    assert client.get(VERIFY_URL).url.startswith(reverse("accounts:login"))
    assert client.post(RESEND_URL).url.startswith(reverse("accounts:login"))


@pytest.mark.django_db
def test_verified_user_is_sent_away_from_verify_page(client):
    client.force_login(VerifiedCustomerFactory())
    assert client.get(VERIFY_URL).url == reverse("menu:index")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "factory, shows_banner",
    [
        (lambda: UserFactory(phone="8065550142"), True),
        (VerifiedCustomerFactory, False),
        (lambda: UserFactory(role=User.Role.EMPLOYEE), False),
    ],
)
def test_verify_banner_shows_only_for_unverified_customers(client, factory, shows_banner):
    client.force_login(factory())
    assert (BANNER in client.get(reverse("menu:index")).content.decode()) is shows_banner


@pytest.mark.django_db
def test_no_banner_when_logged_out(client):
    assert BANNER not in client.get(reverse("menu:index")).content.decode()
