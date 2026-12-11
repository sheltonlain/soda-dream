import pytest
from django.contrib import admin
from django.test import RequestFactory
from django.urls import reverse

from menu.models import AddIn, MenuItem
from menu.tests.factories import AddInFactory, make_item

pytestmark = pytest.mark.django_db


def test_every_admin_changelist_and_add_page_renders(client, admin_user):
    client.force_login(admin_user)
    make_item(name="Cherry Fizz")

    for model, model_admin in admin.site._registry.items():
        info = (model._meta.app_label, model._meta.model_name)
        assert client.get(reverse("admin:{}_{}_changelist".format(*info))).status_code == 200, model
        if model_admin.has_add_permission(_request(admin_user)):
            assert client.get(reverse("admin:{}_{}_add".format(*info))).status_code == 200, model


def _request(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return request


@pytest.mark.parametrize(
    "model, manage_url_name", [(MenuItem, "menu:manage_item_edit"), (AddIn, "menu:manage_add_in_edit")]
)
def test_menu_items_and_add_ins_are_view_only_in_back_office(client, admin_user, model, manage_url_name):
    client.force_login(admin_user)
    thing = make_item(name="Cherry Fizz") if model is MenuItem else AddInFactory(name="Vanilla")
    info = (model._meta.app_label, model._meta.model_name)

    change_page = client.get(reverse("admin:{}_{}_change".format(*info), args=[thing.pk])).content.decode()

    assert client.get(reverse("admin:{}_{}_add".format(*info))).status_code == 403
    assert client.post(reverse("admin:{}_{}_delete".format(*info), args=[thing.pk]), {"post": "yes"}).status_code == 403
    assert reverse(manage_url_name, args=[thing.pk]) in change_page
    assert model.objects.filter(pk=thing.pk).exists()


def test_back_office_links_back_to_the_site(client, admin_user):
    client.force_login(admin_user)

    html = client.get(reverse("admin:index")).content.decode()

    assert "Back to Soda Dream" in html and "Soda Dream menu" in html
    assert f'href="{reverse("menu:manage_home")}"' in html
    assert f'href="{reverse("orders:staff_board")}"' in html
