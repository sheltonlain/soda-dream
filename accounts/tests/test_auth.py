import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from accounts.models import User
from accounts.tests.factories import TEST_PASSWORD, UserFactory


@pytest.mark.django_db
def test_new_user_defaults_to_customer_role():
    user = get_user_model().objects.create_user("newbie", password="x-pass-123")
    assert user.role == User.Role.CUSTOMER
    assert user.is_staff is False


@pytest.mark.django_db
def test_createsuperuser_makes_an_admin_with_django_admin_access():
    user = get_user_model().objects.create_superuser("boss", "boss@example.com", "x-pass-123")
    assert user.role == User.Role.ADMIN
    assert user.is_staff is True


@pytest.mark.django_db
def test_login_and_logout(client):
    user = UserFactory()

    response = client.post(reverse("accounts:login"), {"username": user.username, "password": TEST_PASSWORD})
    assert response.status_code == 302
    assert response.url == reverse("menu:index")
    assert client.get(reverse("menu:index")).context["user"] == user

    response = client.post(reverse("accounts:logout"))
    assert response.status_code == 302
    assert client.get(reverse("menu:index")).context["user"].is_authenticated is False


@pytest.mark.django_db
def test_login_rejects_wrong_password(client):
    user = UserFactory()
    response = client.post(reverse("accounts:login"), {"username": user.username, "password": "wrong"})
    assert response.status_code == 200
    assert response.context["user"].is_authenticated is False


@pytest.mark.django_db
def test_login_redirects_back_to_next(client, employee):
    board = reverse("orders:staff_board")
    response = client.post(
        f"{reverse('accounts:login')}?next={board}",
        {"username": employee.username, "password": TEST_PASSWORD, "next": board},
    )
    assert response.url == board


@pytest.mark.django_db
@pytest.mark.parametrize("who, expected", [("customer", 302), ("employee", 302), ("admin_user", 200)])
def test_only_admins_can_open_django_admin(client, request, who, expected):
    client.force_login(request.getfixturevalue(who))
    assert client.get(reverse("admin:index")).status_code == expected


@pytest.mark.django_db
def test_admin_can_promote_user_role_in_django_admin(client, admin_user):
    target = UserFactory()
    client.force_login(admin_user)
    url = reverse("admin:accounts_user_change", args=[target.pk])

    form = client.get(url).context["adminform"].form
    data = {name: value for name, value in form.initial.items() if value is not None and name != "password"}
    data.update(role=User.Role.ADMIN, date_joined_0="2026-12-01", date_joined_1="09:00:00")
    data.pop("date_joined", None)
    data.pop("last_login", None)
    response = client.post(url, data)

    assert response.status_code == 302, response.context["adminform"].form.errors
    target.refresh_from_db()
    assert target.role == User.Role.ADMIN
    assert target.is_staff is True
    assert target.is_superuser is True
