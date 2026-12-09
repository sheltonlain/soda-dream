from django.urls import path

from . import views

app_name = "menu"

urlpatterns = [
    path("", views.menu_index, name="index"),
    path("manage/", views.ManageHomeView.as_view(), name="manage_home"),
]
