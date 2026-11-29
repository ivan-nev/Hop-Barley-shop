"""Тесты корзины: состав, лимиты, суммы и сообщения пользователю."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

import pytest
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse

from orders.cart import Cart
from products.models import Product

pytestmark = pytest.mark.django_db


def messages_of(response: Any) -> list[str]:
    """Тексты flash-сообщений из ответа."""
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_add_puts_product_into_session(
    client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Товар попадает в ``request.session["cart"]`` под ключом-строкой."""
    response = add_to_cart(product, quantity=2)

    assert response.status_code == 302
    assert session_cart().cart == {str(product.pk): 2}


def test_add_accumulates_quantity(
    product: Product,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Повторное добавление не перезаписывает, а суммирует количество."""
    add_to_cart(product, quantity=2)
    add_to_cart(product, quantity=3)

    assert session_cart().cart[str(product.pk)] == 5


def test_add_without_quantity_adds_one(
    product: Product,
    client: Client,
    session_cart: Callable[[], Cart],
) -> None:
    """Пустая форма — это «одна штука», а не ошибка."""
    client.post(reverse("orders:cart-add", args=[product.slug]), {})

    assert session_cart().cart[str(product.pk)] == 1


def test_add_is_limited_by_stock(
    make_product: Callable[..., Product],
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Больше, чем есть на складе, в корзину не попадёт."""
    limited = make_product(name="Последний", stock=3)

    add_to_cart(limited, quantity=10)

    assert session_cart().cart[str(limited.pk)] == 3


def test_inactive_product_is_not_found(
    make_product: Callable[..., Product],
    client: Client,
    session_cart: Callable[[], Cart],
) -> None:
    """Снятого с продажи товара для вьюхи просто не существует — 404."""
    hidden = make_product(name="Скрытый", is_active=False)

    response = client.post(reverse("orders:cart-add", args=[hidden.slug]), {"quantity": 1})

    assert response.status_code == 404
    assert session_cart().cart == {}


def test_out_of_stock_product_not_added(
    make_product: Callable[..., Product],
    client: Client,
    session_cart: Callable[[], Cart],
) -> None:
    """Товар активен, но остаток нулевой: не добавляем и объясняем почему."""
    sold_out = make_product(name="Распродан", stock=0)

    response = client.post(reverse("orders:cart-add", args=[sold_out.slug]), {"quantity": 1})

    assert response.status_code == 302
    assert session_cart().cart == {}
    assert any("нет в наличии" in text for text in messages_of(response))


def test_cannot_add_zero_or_negative_quantity(
    product: Product,
    client: Client,
    session_cart: Callable[[], Cart],
) -> None:
    """HTML-подсказку ``min="1"`` легко обойти — сервер проверяет сам."""
    response = client.post(
        reverse("orders:cart-add", args=[product.slug]),
        {"quantity": "-5"},
    )

    assert session_cart().cart == {}
    assert any("не меньше 1" in text for text in messages_of(response))


def test_update_changes_quantity(
    product: Product,
    client: Client,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Поле количества на странице корзины меняет число штук."""
    add_to_cart(product, quantity=1)

    client.post(reverse("orders:cart-update", args=[product.slug]), {"quantity": "4"})

    assert session_cart().cart[str(product.pk)] == 4


def test_update_to_zero_removes_position(
    product: Product,
    client: Client,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Ноль в поле количества — это «удалить позицию»."""
    add_to_cart(product, quantity=2)

    client.post(reverse("orders:cart-update", args=[product.slug]), {"quantity": "0"})

    assert session_cart().cart == {}


def test_update_is_limited_by_stock(
    make_product: Callable[..., Product],
    client: Client,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Запросить больше остатка нельзя: корзина обрежет по складу."""
    limited = make_product(name="Последний", stock=2)
    add_to_cart(limited, quantity=1)

    client.post(reverse("orders:cart-update", args=[limited.slug]), {"quantity": "99"})

    assert session_cart().cart[str(limited.pk)] == 2


def test_update_with_garbage_falls_back_to_one(
    product: Product,
    client: Client,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Мусор в поле количества не роняет страницу."""
    add_to_cart(product, quantity=3)

    response = client.post(
        reverse("orders:cart-update", args=[product.slug]),
        {"quantity": "много"},
    )

    assert response.status_code == 302
    assert session_cart().cart[str(product.pk)] == 1


def test_remove_deletes_position(
    product: Product,
    client: Client,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Кнопка «удалить» убирает товар целиком."""
    add_to_cart(product, quantity=2)

    client.post(reverse("orders:cart-remove", args=[product.slug]))

    assert session_cart().cart == {}


def test_totals_count_money_and_units(
    make_product: Callable[..., Product],
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Итог считается по позициям, а ``len`` — по штукам, не по строкам."""
    cheap = make_product(name="Дешёвый", price="100.00", stock=10)
    pricey = make_product(name="Дорогой", price="250.50", stock=10)
    add_to_cart(cheap, quantity=2)
    add_to_cart(pricey, quantity=1)

    cart = session_cart()

    assert cart.get_total_price() == Decimal("450.50")
    assert len(cart) == 3


def test_cart_page_shows_items_and_total(
    product: Product,
    client: Client,
    add_to_cart: Callable[..., Any],
) -> None:
    """Страница корзины показывает позицию и итог."""
    add_to_cart(product, quantity=2)

    response = client.get(reverse("orders:cart-detail"))
    content = response.content.decode()

    assert response.status_code == 200
    assert "Лагер" in content
    assert "498" in content


def test_empty_cart_page_is_ok(client: Client) -> None:
    """Пустая корзина — это не ошибка."""
    response = client.get(reverse("orders:cart-detail"))

    assert response.status_code == 200
    assert list(response.context["cart_items"]) == []
