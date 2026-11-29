"""Тесты личного кабинета: регистрация, вход, история заказов, профиль."""

from __future__ import annotations

from typing import Any, Callable

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from orders.cart import Cart
from orders.models import Order
from products.models import Product

User = get_user_model()

pytestmark = pytest.mark.django_db

REGISTER_URL = reverse("users:register")

VALID_REGISTRATION = {
    "username": "newbie",
    "email": "Newbie@Mail.ru",
    "first_name": "Пётр",
    "last_name": "Новиков",
    "phone": "+7 999 111-22-33",
    "password1": "Ochen-Slozhnyy-Parol-42",
    "password2": "Ochen-Slozhnyy-Parol-42",
}


def test_registration_creates_user_and_logs_in(client: Client) -> None:
    """После регистрации человек сразу вошёл — пароль не вводит дважды."""
    response = client.post(REGISTER_URL, VALID_REGISTRATION)

    assert response.status_code == 302
    assert response["Location"] == reverse("users:account")

    user = User.objects.get(username="newbie")
    # Email приводится к нижнему регистру, чтобы не завести «двойника».
    assert user.email == "newbie@mail.ru"
    # Пароль хранится хешем, а не открытым текстом.
    assert user.password != VALID_REGISTRATION["password1"]
    assert user.check_password(VALID_REGISTRATION["password1"])

    # Вошли: кабинет открывается без редиректа на логин.
    assert client.get(reverse("users:account")).status_code == 200


def test_registration_rejects_mismatched_passwords(client: Client) -> None:
    """Пароли не совпали — пользователь не создан, форма с ошибкой."""
    data = {**VALID_REGISTRATION, "password2": "Drugoy-Parol-42"}

    response = client.post(REGISTER_URL, data)

    assert response.status_code == 200
    assert response.context["form"].errors
    assert not User.objects.filter(username="newbie").exists()


def test_registration_rejects_duplicate_email(
    client: Client,
    make_user: Callable[..., Any],
) -> None:
    """Один email — один аккаунт, причём без учёта регистра."""
    make_user(username="old", email="newbie@mail.ru")

    response = client.post(REGISTER_URL, VALID_REGISTRATION)

    assert response.status_code == 200
    assert "email" in response.context["form"].errors
    assert not User.objects.filter(username="newbie").exists()


def test_account_requires_login(client: Client) -> None:
    """Без входа кабинет недоступен."""
    response = client.get(reverse("users:account"))

    assert response.status_code == 302
    assert reverse("users:login") in response["Location"]


def test_account_shows_only_own_orders(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    other_user: Any,
) -> None:
    """История покупок — только своя: чужие заказы это и адрес, и телефон."""
    own = make_order(product)
    make_order(product, order_user=other_user)

    response = logged_client.get(reverse("users:account"))

    assert response.status_code == 200
    assert list(response.context["orders"]) == [own]


def test_account_filters_by_status(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Фильтр по статусу сужает историю заказов."""
    make_order(product, status=Order.Status.DELIVERED)
    cancelled = make_order(product, status=Order.Status.CANCELLED)

    response = logged_client.get(reverse("users:account"), {"status": "cancelled"})

    assert list(response.context["orders"]) == [cancelled]


def test_account_ignores_unknown_status(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Мусор в фильтре не прячет заказы: показываем всё."""
    order = make_order(product)

    response = logged_client.get(reverse("users:account"), {"status": "vse-zakazy"})

    assert list(response.context["orders"]) == [order]


def test_profile_update_changes_phone(
    logged_client: Client,
    user: Any,
) -> None:
    """Профиль редактируется, изменения сохраняются."""
    response = logged_client.post(
        reverse("users:profile"),
        {
            "first_name": "Иван",
            "last_name": "Петров",
            "email": "ivan@mail.ru",
            "phone": "+7 999 555-44-33",
        },
    )

    assert response.status_code == 302
    user.refresh_from_db()
    assert user.phone == "+7 999 555-44-33"
    assert user.email == "ivan@mail.ru"


def test_profile_rejects_email_of_another_user(
    logged_client: Client,
    other_user: Any,
) -> None:
    """Чужой email занять нельзя."""
    response = logged_client.post(
        reverse("users:profile"),
        {
            "first_name": "",
            "last_name": "",
            "email": other_user.email,
            "phone": "",
        },
    )

    assert response.status_code == 200
    assert "email" in response.context["form"].errors


def test_logout_keeps_cart(
    logged_client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Выход из аккаунта не должен выкидывать товары из корзины.

    Ради этого в проекте свой ``CartLogoutView``: стандартный ``LogoutView``
    чистит сессию целиком, и корзина пропадает.
    """
    add_to_cart(product, quantity=2)

    logged_client.post(reverse("users:logout"))

    assert session_cart().cart == {str(product.pk): 2}
