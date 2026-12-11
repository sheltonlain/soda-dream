from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("accounts/signup/", views.signup, name="signup"),
    path("accounts/login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/verify-phone/", views.verify_phone_view, name="verify_phone"),
    path("accounts/verify-phone/resend/", views.resend_code, name="resend_code"),
    path("rewards/", views.rewards, name="rewards"),
    path("account/", views.account, name="account"),
]
