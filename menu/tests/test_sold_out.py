import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from menu.tests.factories import AddInCategoryFactory, AddInFactory, make_item
from orders.models import Order


@pytest.mark.parametrize("make", [make_item, AddInFactory], ids=["item", "add_in"])
def test_set_sold_out_staff_only_and_leaves_archive_flag(make, employee, customer):
    thing = make()

    thing.set_sold_out(True, employee)
    thing.refresh_from_db()
    assert thing.is_sold_out is True
    assert thing.is_active is True  # sold out is not archived

    with pytest.raises(PermissionDenied):
        thing.set_sold_out(False, customer)
    thing.refresh_from_db()
    assert thing.is_sold_out is True

    thing.set_sold_out(False, employee)
    thing.refresh_from_db()
    assert thing.is_sold_out is False


@pytest.mark.parametrize("make, url_name", [(make_item, "sold_out_item"), (AddInFactory, "sold_out_add_in")])
def test_toggle_endpoint_access_and_htmx_row(client, employee, customer, make, url_name):
    thing = make()
    url = reverse(f"menu:{url_name}", args=[thing.pk])

    response = client.post(url, {"sold_out": "true"})
    assert response.status_code == 302
    assert response.url == f"{reverse('accounts:login')}?next={url}"

    client.force_login(customer)
    assert client.post(url, {"sold_out": "true"}).status_code == 403
    thing.refresh_from_db()
    assert thing.is_sold_out is False

    client.force_login(employee)
    response = client.post(url, {"sold_out": "true"}, headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert [t.name for t in response.templates] == ["menu/_sold_out_row.html"]
    assert b"<html" not in response.content
    thing.refresh_from_db()
    assert thing.is_sold_out is True


SOLD_OUT_URL = reverse("menu:sold_out")
HTMX = {"HX-Request": "true"}


@pytest.fixture
def shop(db):
    flavors = AddInCategoryFactory(name="Flavors")
    fizz = make_item(name="Cherry Fizz", prices=["3.00"])
    fizz.allowed_add_in_categories.set([flavors])
    return {
        "fizz": fizz,
        "archived": make_item(name="Old Cola", is_active=False),
        "vanilla": AddInFactory(category=flavors, name="Vanilla"),
        "old_flavor": AddInFactory(category=flavors, name="Bubblegum", is_active=False),
    }


@pytest.mark.parametrize(
    "who, expected", [("anonymous", 302), ("customer", 403), ("employee", 200), ("admin_user", 200)]
)
def test_sold_out_page_access(client, request, shop, who, expected):
    if who != "anonymous":
        client.force_login(request.getfixturevalue(who))

    assert client.get(SOLD_OUT_URL).status_code == expected


def test_sold_out_page_lists_active_items_and_add_ins_only(client, employee, shop):
    client.force_login(employee)

    content = client.get(SOLD_OUT_URL).content.decode()

    assert "Cherry Fizz" in content and "Vanilla" in content
    assert "Old Cola" not in content and "Bubblegum" not in content
    assert shop["fizz"].get_sold_out_url() in content


def test_toggle_rejects_get_and_archived(client, employee, shop):
    client.force_login(employee)

    assert client.get(shop["fizz"].get_sold_out_url()).status_code == 405
    archived_url = reverse("menu:sold_out_item", args=[shop["archived"].pk])
    assert client.post(archived_url, {"sold_out": "true"}).status_code == 404


def test_toggle_without_htmx_redirects_back_and_back_in_stock_works(client, employee, shop):
    shop["fizz"].set_sold_out(True, employee)
    client.force_login(employee)

    response = client.post(shop["fizz"].get_sold_out_url(), {"sold_out": "false"})

    assert response.status_code == 302 and response.url == SOLD_OUT_URL
    shop["fizz"].refresh_from_db()
    assert shop["fizz"].is_sold_out is False


def test_sold_out_does_not_unarchive(employee, shop):
    shop["archived"].set_sold_out(True, employee)
    shop["archived"].set_sold_out(False, employee)

    shop["archived"].refresh_from_db()
    assert shop["archived"].is_active is False


def test_toggled_item_shows_sold_out_on_menu_and_cannot_be_added(client, employee, customer, shop):
    client.force_login(employee)
    client.post(shop["fizz"].get_sold_out_url(), {"sold_out": "true"}, headers=HTMX)

    client.force_login(customer)
    menu = client.get(reverse("menu:index"))
    assert [i.name for i in menu.context["page_obj"]] == ["Cherry Fizz"]
    assert "Sold out" in menu.content.decode()

    response = client.post(
        reverse("menu:item", args=[shop["fizz"].slug]),
        {"size": shop["fizz"].item_sizes.get().pk, "quantity": 1},
        headers=HTMX,
    )
    assert "sold out" in response.content.decode().lower()
    assert Order.existing_cart(customer) is None or not Order.existing_cart(customer).items.exists()


def test_toggled_add_in_is_unavailable_and_rejected(client, employee, customer, shop):
    client.force_login(employee)
    client.post(shop["vanilla"].get_sold_out_url(), {"sold_out": "true"}, headers=HTMX)

    client.force_login(customer)
    item_url = reverse("menu:item", args=[shop["fizz"].slug])
    assert f'name="addin_{shop["vanilla"].pk}"' not in client.get(item_url).content.decode()

    response = client.post(
        item_url,
        {"size": shop["fizz"].item_sizes.get().pk, "quantity": 1, f"addin_{shop['vanilla'].pk}": 1},
        headers=HTMX,
    )
    assert "sold out" in response.content.decode().lower()
    assert Order.existing_cart(customer) is None or not Order.existing_cart(customer).items.exists()
