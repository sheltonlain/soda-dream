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
    path("checkout/gift-card/", views.checkout_gift_card, name="checkout_gift_card"),
    path("checkout/gift-card/add/", views.checkout_gift_card_add, name="checkout_gift_card_add"),
    path("checkout/rewards/", views.checkout_rewards, name="checkout_rewards"),
    path("checkout/rewards/<int:pk>/apply/", views.checkout_reward_apply, name="checkout_reward_apply"),
    path("checkout/rewards/<int:pk>/remove/", views.checkout_reward_remove, name="checkout_reward_remove"),
    path("checkout/place/", views.checkout_place, name="checkout_place"),
    path("checkout/pay/", views.checkout_pay, name="checkout_pay"),
    path("checkout/complete/", views.checkout_complete, name="checkout_complete"),
    path("orders/", views.my_orders, name="my_orders"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/tracker/", views.order_tracker, name="order_tracker"),
    path("staff/board/", views.staff_board, name="staff_board"),
    path("staff/orders/", views.staff_orders_list, name="staff_orders"),
    path("staff/orders/<int:pk>/", views.staff_order_detail, name="staff_order_detail"),
    path("staff/orders/<int:pk>/advance/", views.staff_order_advance, name="staff_order_advance"),
    path("staff/orders/<int:pk>/cancel/", views.staff_order_cancel, name="staff_order_cancel"),
]
