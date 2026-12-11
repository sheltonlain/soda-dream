from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils.html import escape

from menu.models import AddIn, MenuItem, Size
from menu.queries import menu_items, pos_items
from menu.tests.factories import (
    AddInCategoryFactory,
    AddInFactory,
    MenuCategoryFactory,
    MenuItemFactory,
    MenuItemSizeFactory,
    SizeFactory,
    make_item,
)
from menu.tests.test_manage_forms import item_data, price_key
from orders.tests.factories import OrderItemFactory

# A valid 1x1 GIF, so Pillow accepts the upload.
TINY_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
    b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)

pytestmark = pytest.mark.django_db


def test_delete_refuses_an_ordered_item_and_offers_archive(client, admin_user):
    client.force_login(admin_user)
    client.raise_request_exception = False  # a ProtectedError must reach the admin as a message, not a 500
    never_ordered = make_item(name="Test Fizz")
    ordered = make_item(name="Cherry Fizz")
    OrderItemFactory(item_size=ordered.item_sizes.first())

    gone = client.post(reverse("menu:manage_item_delete", args=[never_ordered.pk]))
    refused = client.post(reverse("menu:manage_item_delete", args=[ordered.pk]), follow=True)

    assert gone.status_code == 302
    assert not MenuItem.objects.filter(pk=never_ordered.pk).exists()
    assert refused.status_code == 200
    assert refused.redirect_chain[-1][0] == reverse("menu:manage_item_edit", args=[ordered.pk])
    assert MenuItem.objects.filter(pk=ordered.pk).exists()
    assert (
        escape("Cherry Fizz has been ordered, so it can't be deleted. Archive it instead.") in refused.content.decode()
    )


# --- Access ----------------------------------------------------------------------------------------------

MANAGE_URLS = [
    ("menu:manage_items", False),
    ("menu:manage_item_create", False),
    ("menu:manage_item_edit", True),
    ("menu:manage_item_delete", True),
    ("menu:manage_add_ins", False),
    ("menu:manage_add_in_create", False),
    ("menu:manage_add_in_edit", "add_in"),
    ("menu:manage_add_in_delete", "add_in"),
]


def _url(name, needs_pk, item, add_in):
    if needs_pk == "add_in":
        return reverse(name, args=[add_in.pk])
    return reverse(name, args=[item.pk]) if needs_pk else reverse(name)


@pytest.mark.parametrize("name, needs_pk", MANAGE_URLS)
def test_manage_pages_are_admin_only(client, customer, employee, admin_user, name, needs_pk):
    item, add_in = make_item(name="Cherry Fizz"), AddInFactory(name="Vanilla")
    url = _url(name, needs_pk, item, add_in)

    assert client.get(url).status_code == 302  # logged out → login
    for user, expected in [(customer, 403), (employee, 403), (admin_user, 200)]:
        client.force_login(user)
        assert client.get(url).status_code == expected, user.role


@pytest.mark.parametrize("name", ["menu:manage_item_archive", "menu:manage_item_delete"])
def test_employees_cannot_archive_or_delete(client, employee, name):
    item = make_item(name="Cherry Fizz")
    client.force_login(employee)

    assert client.post(reverse(name, args=[item.pk]), {"active": "false"}).status_code == 403
    item.refresh_from_db()
    assert item.is_active


# --- Create and edit ------------------------------------------------------------------------------------


def _item_post(category, **fields):
    return item_data(category, description="Bubbly.", **fields)


def test_create_drink_with_a_price_per_size_generates_slug(client, admin_user):
    client.force_login(admin_user)
    sodas, small, large = MenuCategoryFactory(name="Sodas"), SizeFactory(name="Small"), SizeFactory(name="Large")
    flavors = AddInCategoryFactory(name="Flavors")

    response = client.post(
        reverse("menu:manage_item_create"),
        _item_post(
            sodas,
            has_sizes="on",
            is_popular="on",
            allowed_add_in_categories=[flavors.pk],
            **{price_key(small): "3.25", price_key(large): "4.50"},
        ),
    )

    assert response.status_code == 302
    item = MenuItem.objects.get(name="Cherry Fizz")
    assert item.slug == "cherry-fizz"
    assert item.is_popular and item.has_sizes
    assert list(item.allowed_add_in_categories.all()) == [flavors]
    assert {(s.size.name, str(s.price)) for s in item.item_sizes.all()} == {("Small", "3.25"), ("Large", "4.50")}


def test_item_form_shows_a_price_box_per_size_and_no_size_dropdown(client, admin_user):
    client.force_login(admin_user)
    sodas, small, flavors = MenuCategoryFactory(name="Sodas"), SizeFactory(name="Small"), AddInCategoryFactory()

    html = client.get(reverse("menu:manage_item_create")).content.decode()

    assert f'<option value="{sodas.pk}">Sodas</option>' in html
    assert f'name="{price_key(small)}"' in html and 'name="price"' in html
    assert "item_sizes-" not in html  # no size rows to pick from
    assert f'value="{flavors.pk}"' in html
    assert 'enctype="multipart/form-data"' in html


def test_create_drink_missing_a_price_shows_error_and_saves_nothing(client, admin_user):
    client.force_login(admin_user)
    SizeFactory(name="Small")

    response = client.post(reverse("menu:manage_item_create"), _item_post(MenuCategoryFactory(), has_sizes="on"))

    assert response.status_code == 200
    assert "Enter a price for Small." in response.content.decode()
    assert not MenuItem.objects.exists()


def test_rename_keeps_slug_and_updates_price(client, admin_user):
    client.force_login(admin_user)
    item = make_item(name="Cherry Fizz", prices=["3.00"])
    line = item.item_sizes.get()

    response = client.post(
        reverse("menu:manage_item_edit", args=[item.pk]),
        _item_post(item.category, name="Cherry Fizz Deluxe", has_sizes="on", **{price_key(line.size): "3.75"}),
    )

    assert response.status_code == 302
    item.refresh_from_db()
    line.refresh_from_db()
    assert item.name == "Cherry Fizz Deluxe"
    assert item.slug == "cherry-fizz"
    assert line.price == Decimal("3.75")


def test_edit_form_prefills_the_saved_prices(client, admin_user):
    client.force_login(admin_user)
    cookie = MenuItemFactory(name="Sugar Cookie", has_sizes=False)
    MenuItemSizeFactory(item=cookie, size=Size.objects.one_size(), price=Decimal("2.25"))

    form = client.get(reverse("menu:manage_item_edit", args=[cookie.pk])).context["form"]

    assert form["has_sizes"].value() is False
    assert form["price"].value() == Decimal("2.25")


def test_new_item_at_position_0_goes_first_in_its_category(client, admin_user):
    client.force_login(admin_user)
    treats = MenuCategoryFactory(name="Treats")
    first = make_item(name="Lemon Cookie", category=treats, display_order=0)
    second = make_item(name="Pretzel Bites", category=treats, display_order=1)

    form = client.get(reverse("menu:manage_item_create")).context["form"]
    client.post(reverse("menu:manage_item_create"), _item_post(treats, name="Sugar Cookie", price="2.00"))

    assert form["display_order"].value() == 0
    new = MenuItem.objects.get(name="Sugar Cookie")
    first.refresh_from_db()
    second.refresh_from_db()
    assert (new.display_order, first.display_order, second.display_order) == (0, 1, 2)
    assert [i.name for i in menu_items(category=treats)] == ["Sugar Cookie", "Lemon Cookie", "Pretzel Bites"]


def test_photo_upload_saves_and_shows_on_the_menu(client, admin_user, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    client.force_login(admin_user)

    data = _item_post(MenuCategoryFactory(name="Sodas"), price="3.00")
    data["photo"] = SimpleUploadedFile("fizz.gif", TINY_GIF, content_type="image/gif")
    client.post(reverse("menu:manage_item_create"), data)

    item = MenuItem.objects.get()
    assert item.photo.name.startswith("menu/fizz")
    assert (tmp_path / item.photo.name).exists()
    assert item.photo.url in client.get(reverse("menu:index")).content.decode()


def test_non_image_upload_is_rejected(client, admin_user, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    client.force_login(admin_user)
    data = _item_post(MenuCategoryFactory(), price="3.00")
    data["photo"] = SimpleUploadedFile("notes.gif", b"not an image", content_type="image/gif")

    response = client.post(reverse("menu:manage_item_create"), data)

    assert response.status_code == 200
    assert not MenuItem.objects.exists()


# --- Archive -----------------------------------------------------------------------------------------------


def test_archived_item_leaves_menu_and_pos_but_stays_on_past_receipts(client, admin_user):
    from accounts.tests.factories import VerifiedCustomerFactory
    from orders.tests.factories import OrderFactory

    item = make_item(name="Cherry Fizz", is_popular=True)
    maya = VerifiedCustomerFactory()
    order = OrderFactory(placed_by=maya, rewards_account=maya.rewards_account)
    OrderItemFactory(order=order, item_size=item.item_sizes.first(), unit_price=Decimal("3.00"))
    client.force_login(admin_user)

    client.post(reverse("menu:manage_item_archive", args=[item.pk]), {"active": "false"})

    item.refresh_from_db()
    assert not item.is_active
    assert item not in menu_items()
    assert item not in pos_items() and item not in pos_items(q="Cherry")
    assert client.post(reverse("orders:pos_quick_add", args=[item.pk])).status_code == 404
    client.force_login(maya)
    assert "Cherry Fizz" in client.get(reverse("orders:order_detail", args=[order.pk])).content.decode()


def test_restore_brings_an_archived_item_back(client, admin_user):
    item = make_item(name="Cherry Fizz", is_active=False)
    client.force_login(admin_user)

    client.post(reverse("menu:manage_item_archive", args=[item.pk]), {"active": "true"})

    assert item in menu_items()


def test_archive_is_separate_from_sold_out(client, admin_user):
    item = make_item(name="Cherry Fizz", is_sold_out=True)
    client.force_login(admin_user)

    client.post(reverse("menu:manage_item_archive", args=[item.pk]), {"active": "false"})
    client.post(reverse("menu:manage_item_archive", args=[item.pk]), {"active": "true"})

    item.refresh_from_db()
    assert item.is_active and item.is_sold_out


def test_htmx_archive_returns_just_the_row(client, admin_user):
    item = make_item(name="Cherry Fizz")
    client.force_login(admin_user)
    url = reverse("menu:manage_item_archive", args=[item.pk])

    response = client.post(url, {"active": "false"}, headers={"HX-Request": "true"})

    assert [t.name for t in response.templates][0] == "menu/manage/_item_row.html"
    html = response.content.decode()
    assert "<html" not in html
    assert "Archived" in html and "Restore" in html
    item.refresh_from_db()
    assert not item.is_active


def test_item_list_includes_archived_items(client, admin_user):
    make_item(name="Cherry Fizz")
    make_item(name="Old Cola", is_active=False)
    client.force_login(admin_user)

    html = client.get(reverse("menu:manage_items")).content.decode()

    assert "Cherry Fizz" in html and "Old Cola" in html and "Archived" in html


# --- Add-ins -----------------------------------------------------------------------------------------------


def test_create_and_edit_add_in_price(client, admin_user):
    client.force_login(admin_user)
    flavors = AddInCategoryFactory(name="Flavors")
    data = {"name": "Vanilla", "category": flavors.pk, "price": "0.50", "display_order": "0", "is_active": "on"}

    client.post(reverse("menu:manage_add_in_create"), data)
    vanilla = AddIn.objects.get(name="Vanilla")
    client.post(reverse("menu:manage_add_in_edit", args=[vanilla.pk]), {**data, "price": "0.75"})

    vanilla.refresh_from_db()
    assert vanilla.price == Decimal("0.75")


def test_negative_add_in_price_is_rejected(client, admin_user):
    client.force_login(admin_user)
    data = {"name": "Vanilla", "category": AddInCategoryFactory().pk, "price": "-1", "display_order": "0"}

    response = client.post(reverse("menu:manage_add_in_create"), data)

    assert response.status_code == 200
    assert not AddIn.objects.exists()


def test_add_in_delete_and_archive(client, admin_user):
    from orders.tests.factories import OrderItemAddInFactory

    client.force_login(admin_user)
    unused, used = AddInFactory(name="Mint"), AddInFactory(name="Vanilla")
    OrderItemAddInFactory(add_in=used)

    client.post(reverse("menu:manage_add_in_delete", args=[unused.pk]))
    refused = client.post(reverse("menu:manage_add_in_delete", args=[used.pk]), follow=True)
    client.post(reverse("menu:manage_add_in_archive", args=[used.pk]), {"active": "false"})

    assert not AddIn.objects.filter(pk=unused.pk).exists()
    assert refused.redirect_chain[-1][0] == reverse("menu:manage_add_in_edit", args=[used.pk])
    used.refresh_from_db()
    assert not used.is_active
