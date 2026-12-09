from django.urls import path

from . import views

app_name = "menu"

urlpatterns = [
    path("", views.menu_index, name="index"),
    path("menu/<slug:slug>/", views.menu_item, name="item"),
    path("manage/", views.ManageHomeView.as_view(), name="manage_home"),
]
