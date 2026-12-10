from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("cart/", views.cart, name="cart"),
    path("cart/lines/<int:pk>/quantity/", views.cart_line_quantity, name="cart_line_quantity"),
    path("cart/lines/<int:pk>/edit/", views.cart_line_edit, name="cart_line_edit"),
    path("cart/lines/<int:pk>/remove/", views.cart_line_remove, name="cart_line_remove"),
    path("checkout/", views.checkout, name="checkout"),
    path("checkout/summary/", views.checkout_summary, name="checkout_summary"),
    path("checkout/pickup/", views.checkout_pickup, name="checkout_pickup"),
    path("staff/board/", views.staff_board, name="staff_board"),
]
