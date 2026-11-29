"""Тесты API корзины и заказов: права, бизнес-правила, отмена."""

from __future__ import annotations

from typing import Any, Callable, cast

import pytest
from django.http import HttpRequest
from rest_framework.test import APIClient

from orders.cart import Cart
from orders.models import Order
from products.models import Product
from reviews.models import Review

pytestmark = pytest.mark.django_db

CART_URL = "/api/cart/"
ORDERS_URL = "/api/orders/"

ORDER_PAYLOAD = {
    "contact_name": "Иван",
    "contact_phone": "+7 999 000-11-22",
    "contact_email": "buyer@mail.ru",
    "shipping_address": "Москва, ул. Тестовая, 1",
    "payment_method": Order.PaymentMethod.CARD_ONLINE,
}


def cart_dict(api_client: APIClient) -> dict[str, Any]:
    return api_client.get(CART_URL).json()


# ---------------------------------------------------------------------------
# Корзина
# ---------------------------------------------------------------------------
def test_empty_cart_is_ok(api_client: APIClient) -> None:
    """Пустая корзина — 200 с пустым списком, а не 404."""
    data = cart_dict(api_client)

    assert data["items"] == []
    assert data["total_quantity"] == 0


def test_add_product_returns_full_cart(
    api_client: APIClient,
    product: Product,
) -> None:
    """POST отдаёт корзину целиком: 201 и суммы уже посчитаны."""
    response = api_client.post(
        CART_URL,
        {"product_id": product.pk, "quantity": 2},
        format="json",
    )

    data = response.json()
    assert response.status_code == 201
    assert data["items"][0]["quantity"] == 2
    assert data["items"][0]["total"] == "498.00"
    assert data["total_price"] == "498.00"
    assert data["total_quantity"] == 2


def test_add_clamps_quantity_to_stock(
    api_client: APIClient,
    make_product: Callable[..., Product],
) -> None:
    """Больше остатка через API не заказать."""
    limited = make_product(name="Последний", stock=3)

    data = api_client.post(
        CART_URL,
        {"product_id": limited.pk, "quantity": 10},
        format="json",
    ).json()

    assert data["items"][0]["quantity"] == 3


@pytest.mark.parametrize("payload", [{"quantity": 1}, {"product_id": "abc"}])
def test_add_with_bad_payload_returns_400(
    api_client: APIClient,
    payload: dict[str, Any],
) -> None:
    """Кривое тело запроса — 400 от сериализатора."""
    response = api_client.post(CART_URL, payload, format="json")

    assert response.status_code == 400


def test_add_unknown_product_returns_404(api_client: APIClient) -> None:
    response = api_client.post(CART_URL, {"product_id": 999_999}, format="json")

    assert response.status_code == 404


def test_add_inactive_product_returns_404(
    api_client: APIClient,
    make_product: Callable[..., Product],
) -> None:
    hidden = make_product(name="Скрытый", is_active=False)

    response = api_client.post(CART_URL, {"product_id": hidden.pk}, format="json")

    assert response.status_code == 404


def test_patch_changes_and_zero_removes(
    api_client: APIClient,
    product: Product,
) -> None:
    """PATCH: количество меняется, ноль — удаляет позицию."""
    api_client.post(CART_URL, {"product_id": product.pk, "quantity": 2}, format="json")

    changed = api_client.patch(
        CART_URL,
        {"product_id": product.pk, "quantity": 5},
        format="json",
    ).json()
    assert changed["items"][0]["quantity"] == 5

    removed = api_client.patch(
        CART_URL,
        {"product_id": product.pk, "quantity": 0},
        format="json",
    ).json()
    assert removed["items"] == []


def test_patch_missing_position_returns_404(
    api_client: APIClient,
    product: Product,
) -> None:
    """Менять количество у товара, которого нет в корзине, — 404."""
    response = api_client.patch(
        CART_URL,
        {"product_id": product.pk, "quantity": 1},
        format="json",
    )

    assert response.status_code == 404


def test_delete_position_and_clear(
    api_client: APIClient,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """DELETE с product_id убирает позицию, без него — чистит корзину."""
    second = make_product(name="Второй")
    api_client.post(CART_URL, {"product_id": product.pk}, format="json")
    api_client.post(CART_URL, {"product_id": second.pk}, format="json")

    after_one = api_client.delete(f"{CART_URL}?product_id={product.pk}").json()
    assert [row["product_id"] for row in after_one["items"]] == [second.pk]

    after_all = api_client.delete(CART_URL).json()
    assert after_all["items"] == []


def test_delete_unknown_position_returns_404(
    api_client: APIClient,
    product: Product,
) -> None:
    response = api_client.delete(f"{CART_URL}?product_id={product.pk}")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Заказы
# ---------------------------------------------------------------------------
def test_orders_are_private(
    auth_api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
    other_user: Any,
) -> None:
    """Список — только свои заказы, чужой по id — 404."""
    own = make_order(product)
    foreign = make_order(product, order_user=other_user)

    listed = auth_api_client.get(ORDERS_URL).json()
    assert [row["id"] for row in listed["results"]] == [own.pk]
    assert auth_api_client.get(f"{ORDERS_URL}{foreign.pk}/").status_code == 404


def test_checkout_via_api_creates_order(
    auth_api_client: APIClient,
    user: Any,
    product: Product,
    django_capture_on_commit_callbacks: Any,
) -> None:
    """POST /api/orders/ оформляет заказ из сессионной корзины."""
    auth_api_client.post(CART_URL, {"product_id": product.pk, "quantity": 2}, format="json")

    with django_capture_on_commit_callbacks(execute=True):
        response = auth_api_client.post(ORDERS_URL, ORDER_PAYLOAD, format="json")

    data = response.json()
    assert response.status_code == 201
    assert data["status"] == Order.Status.PENDING
    assert data["total_price"] == "498.00"
    assert len(data["items"]) == 1

    product.refresh_from_db()
    assert product.stock == 8
    assert cart_dict(auth_api_client)["items"] == []


def test_checkout_with_empty_cart_returns_400(auth_api_client: APIClient) -> None:
    """Пустая корзина — 400 с понятным текстом, а не 500."""
    response = auth_api_client.post(ORDERS_URL, ORDER_PAYLOAD, format="json")

    assert response.status_code == 400
    assert response.json()["detail"] == "Корзина пуста"


def test_checkout_validates_phone(
    auth_api_client: APIClient,
    product: Product,
) -> None:
    """Телефон проверяется тем же правилом, что и форма на сайте."""
    auth_api_client.post(CART_URL, {"product_id": product.pk}, format="json")

    response = auth_api_client.post(
        ORDERS_URL,
        {**ORDER_PAYLOAD, "contact_phone": "12345"},
        format="json",
    )

    assert response.status_code == 400
    assert "contact_phone" in response.json()
    assert Order.objects.count() == 0


def test_checkout_respects_stock(
    auth_api_client: APIClient,
    product: Product,
) -> None:
    """Остаток кончился после добавления в корзину — заказ не создаётся."""
    auth_api_client.post(CART_URL, {"product_id": product.pk, "quantity": 2}, format="json")
    product.stock = 1
    product.save(update_fields=["stock"])

    response = auth_api_client.post(ORDERS_URL, ORDER_PAYLOAD, format="json")

    assert response.status_code == 400
    assert "в наличии" in response.json()["detail"]
    assert Order.objects.count() == 0


def test_cancel_order_by_patch(
    auth_api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """PATCH переводит заказ в cancelled."""
    order = make_order(product, status=Order.Status.PENDING)

    response = auth_api_client.patch(
        f"{ORDERS_URL}{order.pk}/",
        {"status": Order.Status.CANCELLED},
        format="json",
    )

    order.refresh_from_db()
    assert response.status_code == 200
    assert order.status == Order.Status.CANCELLED


def test_patch_rejects_other_statuses(
    auth_api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Клиент не может «оплатить» заказ через API."""
    order = make_order(product, status=Order.Status.PENDING)

    response = auth_api_client.patch(
        f"{ORDERS_URL}{order.pk}/",
        {"status": Order.Status.PAID},
        format="json",
    )

    order.refresh_from_db()
    assert response.status_code == 400
    assert order.status == Order.Status.PENDING


def test_cancel_by_delete_and_second_cancel_fails(
    auth_api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """DELETE отменяет; повторная отмена уже невозможна."""
    order = make_order(product, status=Order.Status.PENDING)

    first = auth_api_client.delete(f"{ORDERS_URL}{order.pk}/")
    second = auth_api_client.delete(f"{ORDERS_URL}{order.pk}/")

    assert first.status_code == 200
    assert first.json()["status"] == Order.Status.CANCELLED
    assert second.status_code == 400


@pytest.mark.parametrize(
    "status_value",
    [Order.Status.SHIPPED, Order.Status.DELIVERED],
)
def test_shipped_order_cannot_be_cancelled(
    auth_api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
    status_value: str,
) -> None:
    """Отправленный и доставленный заказ отменить нельзя."""
    order = make_order(product, status=status_value)

    response = auth_api_client.delete(f"{ORDERS_URL}{order.pk}/")

    order.refresh_from_db()
    assert response.status_code == 400
    assert order.status == status_value


def test_api_reviews_lists_published_only(
    api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """В API попадают только опубликованные отзывы."""
    make_order(product, status=Order.Status.DELIVERED)
    Review.objects.create(product=product, user=user, rating=5, comment="Хорошо")

    visible = api_client.get(f"/api/products/{product.pk}/reviews/")
    assert visible.status_code == 200
    assert visible.json()["count"] == 1

    Review.objects.update(is_published=False)
    hidden = api_client.get(f"/api/products/{product.pk}/reviews/")
    assert hidden.json()["count"] == 0


def test_api_review_post_requires_purchase(
    api_client: APIClient,
    auth_api_client: APIClient,
    product: Product,
) -> None:
    """POST отзыва: аноним — 401, без покупки — 400."""
    url = f"/api/products/{product.pk}/reviews/"
    payload = {"rating": 5, "comment": "Через API"}

    assert api_client.post(url, payload, format="json").status_code == 401

    response = auth_api_client.post(url, payload, format="json")
    assert response.status_code == 400
    assert Review.objects.count() == 0


def test_api_review_post_creates_review(
    auth_api_client: APIClient,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """После покупки отзыв создаётся и автор проставляется сервером."""
    make_order(product, status=Order.Status.DELIVERED)

    response = auth_api_client.post(
        f"/api/products/{product.pk}/reviews/",
        {"rating": 4, "comment": "Через API"},
        format="json",
    )

    assert response.status_code == 201
    assert response.json()["author"] == user.username
    assert Review.objects.filter(product=product, user=user).count() == 1


def test_cart_survives_session_between_requests(
    api_client: APIClient,
    product: Product,
) -> None:
    """Корзина живёт в сессии: второй запрос видит первый."""

    class _Request:
        def __init__(self, session: Any) -> None:
            self.session = session

    api_client.post(CART_URL, {"product_id": product.pk}, format="json")

    cart = Cart(cast("HttpRequest", _Request(api_client.session)))
    assert cart.cart == {str(product.pk): 1}
