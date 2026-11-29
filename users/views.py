"""Представления приложения ``users``."""

from __future__ import annotations

from typing import Any, cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LogoutView, PasswordChangeView
from django.http import HttpRequest, HttpResponse, HttpResponseBase
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from orders.cart import Cart
from orders.models import Order
from users.models import User
from users.forms import ProfileForm, RegisterForm


class RegisterView(CreateView):
    """Регистрация нового покупателя.

    ``CreateView`` + ``ModelForm`` дают почти всё: отрисовку полей, проверку,
    сохранение. Своё добавляем только в двух местах — запрет регистрации
    для уже вошедших и вход после успешной регистрации.
    """

    form_class = RegisterForm
    template_name = "users/register.html"
    success_url = reverse_lazy("users:account")

    def dispatch(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> HttpResponseBase:
        # Уже вошедшему регистрация не нужна: иначе он заведёт второй аккаунт
        # и не увидит в нём свою историю заказов.
        if request.user.is_authenticated:
            return redirect("users:account")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form: RegisterForm) -> HttpResponse:  # type: ignore[override]
        response = super().form_valid(form)
        # super() уже сохранил пользователя в self.object.
        # TODO 25: войти под только что созданным пользователем
        login(self.request, self.object)
        messages.success(self.request, "Добро пожаловать!")
        # Вход сразу после регистрации: человек не вводит пароль второй раз,
        # а корзина, собранная анонимно, переезжает в новую сессию —
        # тот же cycle_key(), что и при обычном входе.
        return response


class AccountView(LoginRequiredMixin, ListView):
    """Личный кабинет: профиль и история заказов с фильтром по статусу."""

    template_name = "users/account.html"
    context_object_name = "orders"
    paginate_by = 10

    def get_queryset(self):
        # prefetch_related("items") — чтобы посчитать позиции заказа
        # в шаблоне без отдельного запроса на каждый заказ (проблема N+1).
        # cast: mypy видит request.user как «User или AnonymousUser»,
        # а LoginRequiredMixin гарантирует, что здесь всегда User.
        user = cast(User, self.request.user)
        queryset = Order.objects.filter(user=user).prefetch_related(
            "items",
        )
        # Фильтруем только по известным статусам: мусор в адресной строке
        # игнорируем, иначе человек получит пустой список и не поймёт,
        # что сам сломал ссылку.
        status = self.request.GET.get("status")
        if status in Order.Status.values:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        # Список статусов для выпадающего списка фильтра и текущий выбор,
        # чтобы шаблон подсветил активный пункт.
        context["statuses"] = Order.Status.choices
        context["current_status"] = self.request.GET.get("status", "")
        # Для includes/pagination.html: при переходе по страницам надо
        # сохранить ?status=..., иначе фильтр слетит на второй странице.
        params = self.request.GET.copy()
        params.pop("page", None)
        context["querystring"] = params.urlencode()
        return context


class ProfileUpdateView(LoginRequiredMixin, UpdateView):
    """Редактирование своего профиля."""

    form_class = ProfileForm
    template_name = "users/profile_form.html"
    success_url = reverse_lazy("users:account")

    def get_object(self, queryset: Any = None):
        return self.request.user

    def form_valid(self, form: ProfileForm) -> HttpResponse:  # type: ignore[override]
        messages.success(self.request, "Профиль обновлён")
        return super().form_valid(form)


class AccountPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    """Смена пароля с проверкой старого.

    ``PasswordChangeView`` сам вызывает ``update_session_auth_hash()``,
    поэтому после смены пароля человека не выбрасывает на страницу входа:
    хеш пароля в сессии обновляется вместе с паролем в базе.
    """

    template_name = "users/password_change.html"
    success_url = reverse_lazy("users:account")

    def form_valid(self, form: Any) -> HttpResponse:
        messages.success(self.request, "Пароль изменён")
        return super().form_valid(form)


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
