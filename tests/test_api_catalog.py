"""Тесты REST API: каталог, документация и права доступа."""

from __future__ import annotations

from typing import Any, Callable

import pytest
from rest_framework.test import APIClient

from products.models import Product

pytestmark = pytest.mark.django_db


def test_catalog_list_returns_pagination(
    api_client: APIClient,
    product: Product,
) -> None:
    """Список пагинирован: клиент знает count/next/previous."""
    response = api_client.get("/api/products/")

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["name"] == "Лагер"


def test_catalog_hides_inactive_products(
    api_client: APIClient,
    make_product: Callable[..., Product],
) -> None:
    """Снятый с продажи товар в API не попадает."""
    make_product(name="Скрытый", is_active=False)

    response = api_client.get("/api/products/")

    assert response.json()["count"] == 0


def test_catalog_filter_by_category_includes_children(
    api_client: APIClient,
    product: Product,
    child_category: Any,
    make_product: Callable[..., Product],
) -> None:
    """Категория-родитель отдаёт и товары подкатегорий."""
    make_product(name="Светлое №1", product_category=child_category)

    response = api_client.get("/api/products/", {"category": "pivo"})

    names = {item["name"] for item in response.json()["results"]}
    assert names == {"Лагер", "Светлое №1"}


def test_catalog_unknown_category_is_empty(
    api_client: APIClient,
    product: Product,
) -> None:
    """Опечатка в slug'е — пустая страница, а не весь каталог."""
    response = api_client.get("/api/products/", {"category": "net-takoy"})

    assert response.json()["count"] == 0


def test_catalog_price_and_search_filters(
    api_client: APIClient,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """Фильтры цены и поиска работают вместе."""
    make_product(name="Дорогой", price="900.00")

    response = api_client.get("/api/products/", {"min_price": "500", "q": "Дорогой"})

    assert response.json()["count"] == 1


def test_catalog_page_out_of_range_returns_404(
    api_client: APIClient,
    product: Product,
) -> None:
    """Номер страницы за пределами выборки — 404, как и положено."""
    response = api_client.get("/api/products/", {"page": 999})

    assert response.status_code == 404


def test_product_detail_has_description_and_absolute_image_url(
    api_client: APIClient,
    product: Product,
) -> None:
    """Детальная карточка: описание, галерея и поля для скоринга."""
    response = api_client.get(f"/api/products/{product.pk}/")

    data = response.json()
    assert response.status_code == 200
    assert data["description"] == "Описание: Лагер"
    assert data["images"] == []
    assert data["rating_avg"] is None
    assert data["reviews_count"] == 0


def test_inactive_product_detail_returns_404(
    api_client: APIClient,
    make_product: Callable[..., Product],
) -> None:
    hidden = make_product(name="Скрытый", is_active=False)

    assert api_client.get(f"/api/products/{hidden.pk}/").status_code == 404


def test_schema_and_docs_are_available(api_client: APIClient) -> None:
    """/api/schema/ отдаёт OpenAPI, /api/docs/ — Swagger UI."""
    schema = api_client.get("/api/schema/")
    docs = api_client.get("/api/docs/")

    assert schema.status_code == 200
    assert docs.status_code == 200
    assert "openapi" in schema.content.decode().lower()
    assert "/api/cart/" in schema.content.decode()


def test_register_endpoint_creates_user(
    api_client: APIClient,
) -> None:
    """Регистрация через API: пароль не возвращается, email нормализуется."""
    response = api_client.post(
        "/api/users/register/",
        {
            "username": "api_newbie",
            "email": "API_Newbie@Mail.ru",
            "password": "Ochen-Slozhnyy-Parol-42",
            "password2": "Ochen-Slozhnyy-Parol-42",
        },
        format="json",
    )

    assert response.status_code == 201
    assert "password" not in response.json()
    assert response.json()["email"] == "api_newbie@mail.ru"


def test_jwt_login_returns_tokens(
    api_client: APIClient,
    user: Any,
) -> None:
    """Логин по JWT отдаёт пару access/refresh."""
    response = api_client.post(
        "/api/users/login/",
        {"username": user.username, "password": "super-secret-1"},
        format="json",
    )

    data = response.json()
    assert response.status_code == 200
    assert set(data) == {"access", "refresh"}


def test_orders_require_jwt(
    api_client: APIClient,
    user: Any,
) -> None:
    """С настоящим JWT-заголовком заказы открываются, без него — 401."""
    assert api_client.get("/api/orders/").status_code == 401

    tokens = api_client.post(
        "/api/users/login/",
        {"username": user.username, "password": "super-secret-1"},
        format="json",
    ).json()
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    assert api_client.get("/api/orders/").status_code == 200
