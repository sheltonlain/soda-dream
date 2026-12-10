from django.urls import path

from . import views
from .models import AddIn, MenuItem

app_name = "menu"

urlpatterns = [
    path("", views.menu_index, name="index"),
    path("menu/<slug:slug>/", views.menu_item, name="item"),
    path("staff/sold-out/", views.sold_out, name="sold_out"),
    path("staff/sold-out/items/<int:pk>/", views.sold_out_toggle, {"model": MenuItem}, name="sold_out_item"),
    path("staff/sold-out/add-ins/<int:pk>/", views.sold_out_toggle, {"model": AddIn}, name="sold_out_add_in"),
    path("manage/", views.ManageHomeView.as_view(), name="manage_home"),
]
