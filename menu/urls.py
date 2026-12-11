from django.urls import path

from . import manage_views, views
from .models import AddIn, MenuItem

app_name = "menu"

urlpatterns = [
    path("", views.menu_index, name="index"),
    path("menu/<slug:slug>/", views.menu_item, name="item"),
    path("staff/sold-out/", views.sold_out, name="sold_out"),
    path("staff/sold-out/items/<int:pk>/", views.sold_out_toggle, {"model": MenuItem}, name="sold_out_item"),
    path("staff/sold-out/add-ins/<int:pk>/", views.sold_out_toggle, {"model": AddIn}, name="sold_out_add_in"),
    path("manage/", views.ManageHomeView.as_view(), name="manage_home"),
    # Menu items
    path("manage/menu-items/", manage_views.MenuItemListView.as_view(), name="manage_items"),
    path("manage/menu-items/new/", manage_views.MenuItemCreateView.as_view(), name="manage_item_create"),
    path("manage/menu-items/<int:pk>/", manage_views.MenuItemUpdateView.as_view(), name="manage_item_edit"),
    path(
        "manage/menu-items/<int:pk>/archive/",
        manage_views.ArchiveView.as_view(
            model=MenuItem,
            success_url_name="menu:manage_items",
            row_template="menu/manage/_item_row.html",
            row_context_name="item",
        ),
        name="manage_item_archive",
    ),
    path(
        "manage/menu-items/<int:pk>/delete/",
        manage_views.ProtectedDeleteView.as_view(
            model=MenuItem,
            success_url_name="menu:manage_items",
            edit_url_name="menu:manage_item_edit",
            archive_url_name="menu:manage_item_archive",
        ),
        name="manage_item_delete",
    ),
    # Add-ins
    path("manage/add-ins/", manage_views.AddInListView.as_view(), name="manage_add_ins"),
    path("manage/add-ins/new/", manage_views.AddInCreateView.as_view(), name="manage_add_in_create"),
    path("manage/add-ins/<int:pk>/", manage_views.AddInUpdateView.as_view(), name="manage_add_in_edit"),
    path(
        "manage/add-ins/<int:pk>/archive/",
        manage_views.ArchiveView.as_view(
            model=AddIn,
            success_url_name="menu:manage_add_ins",
            row_template="menu/manage/_add_in_row.html",
            row_context_name="add_in",
        ),
        name="manage_add_in_archive",
    ),
    path(
        "manage/add-ins/<int:pk>/delete/",
        manage_views.ProtectedDeleteView.as_view(
            model=AddIn,
            success_url_name="menu:manage_add_ins",
            edit_url_name="menu:manage_add_in_edit",
            archive_url_name="menu:manage_add_in_archive",
        ),
        name="manage_add_in_delete",
    ),
]
