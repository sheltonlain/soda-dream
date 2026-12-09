import pytest
from django.urls import reverse

STAFF_URL = reverse("orders:staff_board")  # function view, role_required decorator
MANAGE_URL = reverse("menu:manage_home")  # class view, RoleRequiredMixin


@pytest.mark.django_db
@pytest.mark.parametrize(
    "who, url, expected",
    [
        ("anonymous", STAFF_URL, 302),
        ("anonymous", MANAGE_URL, 302),
        ("customer", STAFF_URL, 403),
        ("customer", MANAGE_URL, 403),
        ("employee", STAFF_URL, 200),
        ("employee", MANAGE_URL, 403),
        ("admin_user", STAFF_URL, 200),
        ("admin_user", MANAGE_URL, 200),
    ],
)
def test_role_access_to_staff_and_manage_pages(client, request, who, url, expected):
    if who != "anonymous":
        client.force_login(request.getfixturevalue(who))

    response = client.get(url)

    assert response.status_code == expected
    if expected == 302:
        assert response.url == f"{reverse('accounts:login')}?next={url}"
