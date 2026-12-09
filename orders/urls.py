from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("staff/board/", views.staff_board, name="staff_board"),
]
