"""Тесты оформления заказа: заказ, остатки, письма и доступ к чужим заказам."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

import pytest
from django.contrib.messages import get_messages
from django.core import mail
from django.test import Client
from django.urls import reverse

from orders.cart import Cart
from orders.models import Order
from products.models import Product

pytestmark = pytest.mark.django_db

CHECKOUT_URL = reverse("orders:checkout")

VALID_DATA = {
    "contact_name": "Иван",
    "contact_phone": "+7 999 000-11-22",
    "contact_email": "buyer@mail.ru",
    "shipping_address": "Москва, ул. Тестовая, 1",
    "comment": "позвонить заранее",
    "payment_method": Order.PaymentMethod.CARD_ONLINE,
}


@pytest.fixture(autouse=True)
def locmem_mail(settings: Any) -> None:
    """Письма складываются в ``mail.outbox`` вместо печати в консоль.

    В настройках проекта стоит console-бэкенд (письма видны в терминале),
    а тестам нужен способ их проверить — подменяем на locmem.
    """
    settings.MAILERS = {
        "default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"},
    }
    mail.outbox.clear()


def messages_of(response: Any) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_anonymous_with_empty_cart_sees_cart(
    client: Client,
) -> None:
    """Порядок проверок: сначала «есть ли что заказывать», потом вход.

    Пустая корзина важнее: незачем отправлять человека логиниться ради
    заказа, которого не будет.
    """
    response = client.get(CHECKOUT_URL)

    assert response.status_code == 302
    assert response["Location"] == reverse("orders:cart-detail")
    assert any("Корзина пуста" in text for text in messages_of(response))


def test_anonymous_with_filled_cart_is_redirected_to_login(
    client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
) -> None:
    """Гость с товарами в корзине уходит на вход, а после — назад на /checkout/."""
    add_to_cart(product, quantity=1)

    response = client.get(CHECKOUT_URL)

    assert response.status_code == 302
    assert reverse("users:login") in response["Location"]
    assert "next=" in response["Location"]


def test_empty_cart_redirects_to_cart(
    logged_client: Client,
) -> None:
    """С пустой корзиной на страницу оформления не пускаем."""
    response = logged_client.get(CHECKOUT_URL)

    assert response.status_code == 302
    assert response["Location"] == reverse("orders:cart-detail")
    assert any("Корзина пуста" in text for text in messages_of(response))


def test_checkout_creates_order_and_items(
    logged_client: Client,
    user: Any,
    product: Product,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
    django_capture_on_commit_callbacks: Any,
) -> None:
    """Успешное оформление: заказ, позиция, списание остатка, чистая корзина."""
    add_to_cart(product, quantity=2)

    with django_capture_on_commit_callbacks(execute=True):
        response = logged_client.post(CHECKOUT_URL, VALID_DATA)

    order = Order.objects.get(user=user)
    assert response.status_code == 302
    assert response["Location"] == reverse("orders:checkout-done", args=[order.pk])

    assert order.status == Order.Status.PENDING
    assert order.total_price == Decimal("498.00")
    assert order.contact_phone == "+7 999 000-11-22"

    item = order.items.get()
    assert item.product == product
    assert item.quantity == 2
    # Снапшот цены: если товар подорожает, история заказов не изменится.
    assert item.price == product.price

    product.refresh_from_db()
    assert product.stock == 8
    assert session_cart().cart == {}


def test_checkout_sends_two_emails(
    logged_client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
    django_capture_on_commit_callbacks: Any,
) -> None:
    """Покупателю — подтверждение, менеджеру — уведомление."""
    add_to_cart(product, quantity=1)

    with django_capture_on_commit_callbacks(execute=True):
        logged_client.post(CHECKOUT_URL, VALID_DATA)

    assert len(mail.outbox) == 2
    recipients = {address for message in mail.outbox for address in message.to}
    assert "buyer@mail.ru" in recipients
    assert "manager@hopandbarley.local" in recipients
    assert "Лагер" in mail.outbox[0].body


def test_checkout_does_not_send_email_on_failure(
    logged_client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
    django_capture_on_commit_callbacks: Any,
) -> None:
    """Неудачная попытка не должна тревожить менеджера письмом."""
    add_to_cart(product, quantity=1)
    product.stock = 0
    product.save(update_fields=["stock"])

    with django_capture_on_commit_callbacks(execute=True):
        logged_client.post(CHECKOUT_URL, VALID_DATA)

    assert mail.outbox == []
    assert Order.objects.count() == 0


def test_not_enough_stock_keeps_user_on_page(
    logged_client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
    session_cart: Callable[[], Cart],
) -> None:
    """Остаток кончился, пока товар лежал в корзине: заказа нет, корзина цела.

    Это проверка бизнес-правила «нельзя купить больше, чем есть»: остаток
    изменился уже после того, как товар попал в корзину.
    """
    add_to_cart(product, quantity=2)
    product.stock = 1
    product.save(update_fields=["stock"])

    response = logged_client.post(CHECKOUT_URL, VALID_DATA)

    assert response.status_code == 200
    assert Order.objects.count() == 0
    assert session_cart().cart[str(product.pk)] == 2
    assert "в наличии" in response.content.decode().lower()


def test_inactive_product_in_cart_blocks_checkout(
    logged_client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
) -> None:
    """Товар сняли с продажи, пока он был в корзине — оформить нельзя."""
    add_to_cart(product, quantity=1)
    product.is_active = False
    product.save(update_fields=["is_active"])

    response = logged_client.post(CHECKOUT_URL, VALID_DATA)

    assert response.status_code == 200
    assert Order.objects.count() == 0


@pytest.mark.parametrize(
    "phone",
    ["12345", "", "+7 999"],
)
def test_phone_is_validated_by_form(
    logged_client: Client,
    product: Product,
    add_to_cart: Callable[..., Any],
    phone: str,
) -> None:
    """Телефон короче 10 цифр — ошибка формы, а не заказ."""
    add_to_cart(product, quantity=1)
    data = {**VALID_DATA, "contact_phone": phone}

    response = logged_client.post(CHECKOUT_URL, data)

    assert response.status_code == 200
    assert "contact_phone" in response.context["form"].errors
    assert Order.objects.count() == 0


def test_checkout_done_page_shows_only_own_order(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    other_user: Any,
) -> None:
    """Чужой заказ по прямому адресу не показывается — 404."""
    own = make_order(product, order_user=other_user)
    foreign = make_order(product, order_user=other_user)

    assert (
        logged_client.get(reverse("orders:checkout-done", args=[own.pk])).status_code
        == 404
    )
    assert (
        logged_client.get(reverse("orders:order-detail", args=[foreign.pk])).status_code
        == 404
    )


def test_order_detail_shows_own_order(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Свой заказ открывается и показывает позиции."""
    order = make_order(product, quantity=2)

    response = logged_client.get(reverse("orders:order-detail", args=[order.pk]))

    assert response.status_code == 200
    assert response.context["order"] == order
    assert "Лагер" in response.content.decode()
