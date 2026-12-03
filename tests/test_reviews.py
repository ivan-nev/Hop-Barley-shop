"""Тесты отзывов: кто может писать, что видно на странице товара."""

from __future__ import annotations

from typing import Any, Callable

import pytest
from django.test import Client
from django.urls import reverse

from orders.models import Order
from products.models import Product
from reviews.models import Review

pytestmark = pytest.mark.django_db


def review_url(product: Product) -> str:
    return reverse("reviews:review-create", args=[product.slug])


def test_review_requires_login(client: Client, product: Product) -> None:
    """Анонимный отзыв невозможен: автора некуда записать."""
    response = client.get(review_url(product))

    assert response.status_code == 302
    assert reverse("users:login") in response["Location"]


def test_cannot_review_without_order(
    logged_client: Client,
    product: Product,
) -> None:
    """Заказа не было — отзыв не сохраняется, ошибка видна на форме."""
    response = logged_client.post(review_url(product), {"rating": 5, "comment": "Класс"})

    assert response.status_code == 200
    assert "после оформления заказа" in str(response.context["form"].errors)
    assert Review.objects.count() == 0


def test_review_after_delivered_order(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """Товар получен — отзыв создаётся и появляется на странице товара."""
    make_order(product, status=Order.Status.DELIVERED)

    response = logged_client.post(
        review_url(product),
        {"rating": 5, "comment": "Отличный лагер"},
    )

    assert response.status_code == 302
    review = Review.objects.get(product=product, user=user)
    assert review.rating == 5
    assert review.is_published is True

    page = logged_client.get(product.get_absolute_url())
    assert "Отличный лагер" in page.content.decode()


def test_review_after_paid_order_is_allowed(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Оплаченного заказа достаточно: ждать доставки не обязательно."""
    make_order(product, status=Order.Status.PAID)

    logged_client.post(review_url(product), {"rating": 4, "comment": "Норм"})

    assert Review.objects.filter(product=product).count() == 1


def test_review_right_after_checkout_is_allowed(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """Свежий заказ (ожидает оплаты) уже даёт право на отзыв.

    Именно в этот статус попадает заказ сразу после оформления, поэтому
    отзыв можно оставить, не дожидаясь оплаты и доставки.
    """
    make_order(product, status=Order.Status.PENDING)

    response = logged_client.post(
        review_url(product),
        {"rating": 5, "comment": "Оформил и сразу написал"},
    )

    assert response.status_code == 302
    assert Review.objects.filter(product=product, user=user).count() == 1


def test_cancelled_order_does_not_give_review_right(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Отменённый заказ — не покупка."""
    make_order(product, status=Order.Status.CANCELLED)

    logged_client.post(review_url(product), {"rating": 5, "comment": "Обман"})

    assert Review.objects.count() == 0


def test_one_review_per_product(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """Второй отзыв на тот же товар не создаётся."""
    make_order(product, status=Order.Status.DELIVERED)
    Review.objects.create(product=product, user=user, rating=3, comment="Первый")

    response = logged_client.get(review_url(product))

    assert response.status_code == 302
    assert Review.objects.filter(product=product, user=user).count() == 1


@pytest.mark.parametrize("rating", [0, 6, 10])
def test_rating_out_of_range_is_rejected(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    rating: int,
) -> None:
    """Оценка вне 1..5 — ошибка формы."""
    make_order(product, status=Order.Status.DELIVERED)

    response = logged_client.post(
        review_url(product),
        {"rating": rating, "comment": "Мимо"},
    )

    assert response.status_code == 200
    assert "rating" in response.context["form"].errors
    assert Review.objects.count() == 0


def test_hidden_review_is_not_public(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """Скрытый модератором отзыв не показывается на странице товара.

    Отзыв создаём «легально» (с покупкой): Review.save сам проверяет
    это правило, а модератор потом скрывает его флагом is_published.
    """
    make_order(product, status=Order.Status.DELIVERED)
    Review.objects.create(
        product=product,
        user=user,
        rating=1,
        comment="Этот отзыв скрыт",
        is_published=False,
    )

    page = logged_client.get(product.get_absolute_url())

    assert "Этот отзыв скрыт" not in page.content.decode()


def test_review_form_shown_only_to_buyer(
    logged_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Форма отзыва есть в контексте только у покупателя без отзыва."""
    page = logged_client.get(product.get_absolute_url())
    assert page.context["review_form"] is None
    assert page.context["can_review"] is False

    make_order(product, status=Order.Status.DELIVERED)
    page = logged_client.get(product.get_absolute_url())

    assert page.context["can_review"] is True
    assert page.context["review_form"] is not None
