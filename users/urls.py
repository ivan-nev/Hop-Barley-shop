"""URL-маршруты приложения ``users``."""

from __future__ import annotations

from django.contrib.auth import views as auth_views
from django.urls import path

from users import views

app_name = "users"

urlpatterns = [
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="users/login.html"),
        name="login",
    ),
    # Свой LogoutView: сохраняет корзину при выходе (см. users/views.py).
    path("logout/", views.CartLogoutView.as_view(), name="logout"),
    path("account/", views.AccountView.as_view(), name="account"),
]
