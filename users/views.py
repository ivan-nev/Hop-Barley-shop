"""Представления приложения ``users``."""

from __future__ import annotations

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class AccountView(LoginRequiredMixin, TemplateView):
    """Личный кабинет.

    Пока заглушка: профиль, история заказов и смена пароля
    появятся на шаге «Аккаунт».
    """

    template_name = "users/account.html"
