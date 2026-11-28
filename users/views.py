"""Представления приложения ``users``."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LogoutView
from django.http import HttpRequest, HttpResponse
from django.views.generic import TemplateView

from orders.cart import Cart


class AccountView(LoginRequiredMixin, TemplateView):
    """Личный кабинет.

    Пока заглушка: профиль, история заказов и смена пароля
    появятся на шаге «Аккаунт».
    """

    template_name = "users/account.html"


class CartLogoutView(LogoutView):
    """Выход из аккаунта, который не выбрасывает корзину.

    Обычный ``LogoutView`` вызывает ``django.contrib.auth.logout()``,
    а тот делает ``request.session.flush()`` — удаляет строку сессии
    вместе с корзиной. Человек выходит из аккаунта и теряет товары,
    которые собирал полчаса.

    Здесь корзина запоминается до выхода и возвращается в новую сессию
    после. Побочный эффект: после выхода у браузера появляется новый
    ``sessionid`` (старый удалён), но корзина в нём уже лежит.

    Важно: сохраняем именно корзину, а не всю сессию. Класть обратно
    ``_auth_user_id`` и прочее нельзя — это был бы «выход без выхода».
    """

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        # Копия обязательна: дальше сессию очистят, а нам нужен снимок.
        cart_data = Cart(request).cart.copy()

        response = super().post(request, *args, **kwargs)

        if cart_data:
            # Пишем уже в новую (пустую) сессию: save() создаст её заново,
            # а SessionMiddleware выдаст браузеру свежий sessionid.
            request.session[settings.CART_SESSION_ID] = cart_data
            request.session.modified = True
            messages.info(
                request,
                "Вы вышли из аккаунта. Товары в корзине сохранены.",
            )
        else:
            messages.info(request, "Вы вышли из аккаунта.")

        return response
