from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("account/gift-cards/add/", views.add_gift_card, name="add_gift_card"),
    path("account/gift-cards/<int:pk>/give-away/", views.give_away_gift_card, name="give_away_gift_card"),
]
