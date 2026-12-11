import pytest
from django.urls import reverse

from menu.tests.factories import MenuCategoryFactory, make_item

URL = reverse("menu:index")


@pytest.fixture
def menu(db):
    sodas = MenuCategoryFactory(name="Sodas", display_order=1)
    treats = MenuCategoryFactory(name="Treats", display_order=2)
    make_item(name="Cherry Fizz", category=sodas, prices=["3.25", "4.50"])
    make_item(name="Lime Rickey", category=sodas, is_sold_out=True)
    make_item(name="Sugar Cookie", category=treats, prices=["2.00"])
    make_item(name="Old Cola", category=sodas, is_active=False)
    return {"sodas": sodas, "treats": treats}


def test_full_page_for_normal_request(client, menu):
    response = client.get(URL)

    assert response.status_code == 200
    assert [t.name for t in response.templates][0] == "menu/index.html"
    assert b'id="menu-filters"' in response.content
    assert "HX-Request" in response["Vary"]


def test_htmx_request_returns_only_results_partial(client, menu):
    response = client.get(URL, {"q": "fizz"}, headers={"HX-Request": "true"})

    assert response.status_code == 200
    assert [t.name for t in response.templates] == ["menu/_results.html"]
    assert b"<html" not in response.content
    assert b"Cherry Fizz" in response.content
    assert b"Sugar Cookie" not in response.content


def test_history_restore_request_gets_full_page(client, menu):
    headers = {"HX-Request": "true", "HX-History-Restore-Request": "true"}
    response = client.get(URL, headers=headers)

    assert b"<html" in response.content


def test_url_params_drive_tab_search_sort_and_page(client, menu):
    response = client.get(URL, {"category": menu["sodas"].pk, "q": "i", "sort": "name"})

    items = [item.name for item in response.context["page_obj"]]
    assert items == ["Cherry Fizz", "Lime Rickey"]
    assert response.context["filters"] == {"q": "i", "category": menu["sodas"], "sort": "name"}
    # Tab counts follow the search: "i" matches both sodas and the cookie.
    assert response.context["tabs"] == [(None, 3), (menu["sodas"], 2), (menu["treats"], 1)]


def test_invalid_params_fall_back_to_defaults(client, menu):
    response = client.get(URL, {"category": "999", "sort": "password", "page": "abc"})

    assert response.status_code == 200
    assert response.context["filters"] == {"q": "", "category": None, "sort": "popular"}
    assert response.context["page_obj"].number == 1


def test_inactive_category_param_is_ignored(client, menu):
    retired = MenuCategoryFactory(name="Retired", is_active=False)
    response = client.get(URL, {"category": retired.pk})

    assert response.context["filters"]["category"] is None


def test_paginates_twelve_per_page(client, db):
    category = MenuCategoryFactory(name="Sodas")
    for i in range(14):
        make_item(name=f"Soda {i:02}", category=category)

    page1 = client.get(URL)
    page2 = client.get(URL, {"page": 2})

    assert len(page1.context["page_obj"]) == 12
    assert [item.name for item in page2.context["page_obj"]] == ["Soda 12", "Soda 13"]


def test_cards_show_sold_out_label_starting_price_and_badge_only_on_all_tab(client, menu):
    all_tab = client.get(URL).content.decode()
    sodas_tab = client.get(URL, {"category": menu["sodas"].pk}).content.decode()

    assert "Sold out" in all_tab
    assert "from $3.25" in all_tab
    assert "from $2.00" in all_tab  # always two decimal places
    assert "Old Cola" not in all_tab
    assert 'badge badge-ghost badge-sm">Sodas' in all_tab
    assert 'badge badge-ghost badge-sm">Sodas' not in sodas_tab


def test_item_without_sizes_hides_the_size_choice_but_still_adds(client, db):
    from accounts.tests.factories import VerifiedCustomerFactory
    from menu.models import Size
    from menu.tests.factories import MenuItemFactory, MenuItemSizeFactory
    from orders.models import Order

    cookie = MenuItemFactory(name="Sugar Cookie", has_sizes=False)
    one = MenuItemSizeFactory(item=cookie, size=Size.objects.one_size())
    maya = VerifiedCustomerFactory()
    client.force_login(maya)
    url = reverse("menu:item", args=[cookie.slug])

    html = client.get(url).content.decode()
    client.post(url, {"size": one.pk, "quantity": 2})

    assert "Regular" not in html and ">Size<" not in html
    assert f'type="hidden" name="size" value="{one.pk}"' in html
    assert Order.existing_cart(maya).items.get().item_size == one
    assert "Regular" not in client.get(reverse("orders:cart")).content.decode()
    assert one.size_label == ""


def test_size_label_names_drink_sizes(db):
    from menu.tests.factories import MenuItemSizeFactory, SizeFactory

    assert MenuItemSizeFactory(size=SizeFactory(name="Large")).size_label == "Large"
