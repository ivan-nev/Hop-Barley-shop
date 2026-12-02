"""Общие фикстуры: pytest-django подставляет их по имени в тестах.

Фикстура — это функция, которая готовит данные. Тест просит её в аргументах,
а pytest сам вызывает её до теста и убирает созданное после. Благодаря
фикстуре ``db`` pytest-django оборачивает тест в транзакцию и откатывает
её — база после тестов остаётся такой же, какой была.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, cast

import pytest
from django.contrib.auth import get_user_model
from django.http import HttpRequest
from django.test import Client
from django.urls import reverse
from rest_framework.test import APIClient

from orders.cart import Cart
from orders.models import Order, OrderItem
from products.models import Category, Product

User = get_user_model()

PASSWORD = "super-secret-1"


# ---------------------------------------------------------------------------
# Каталог
# ---------------------------------------------------------------------------
@pytest.fixture
def make_category(db: None) -> Callable[..., Category]:
    """Фабрика категорий: ``make_category("Пиво")`` или с ``parent=...``."""

    def factory(name: str = "Пиво", parent: Category | None = None) -> Category:
        return Category.objects.create(name=name, parent=parent)

    return factory


@pytest.fixture
def category(make_category: Callable[..., Category]) -> Category:
    """Корневая категория «Пиво»."""
    return make_category()


@pytest.fixture
def child_category(
    category: Category,
    make_category: Callable[..., Category],
) -> Category:
    """Подкатегория «Светлое» внутри «Пива»."""
    return make_category(name="Светлое", parent=category)


@pytest.fixture
def make_product(
    category: Category,
) -> Callable[..., Product]:
    """Фабрика товаров с разумными значениями по умолчанию."""

    def factory(
        name: str = "Лагер",
        price: str = "249.00",
        stock: int = 10,
        is_active: bool = True,
        product_category: Category | None = None,
        **kwargs: Any,
    ) -> Product:
        return Product.objects.create(
            name=name,
            description=kwargs.pop("description", f"Описание: {name}"),
            price=Decimal(price),
            stock=stock,
            is_active=is_active,
            category=product_category or category,
            **kwargs,
        )

    return factory


@pytest.fixture
def product(make_product: Callable[..., Product]) -> Product:
    """Обычный товар в наличии."""
    return make_product()


# ---------------------------------------------------------------------------
# Пользователи
# ---------------------------------------------------------------------------
@pytest.fixture
def make_user(db: None) -> Callable[..., Any]:
    """Фабрика пользователей с одинаковым паролем."""

    def factory(username: str = "buyer", **kwargs: Any) -> Any:
        return User.objects.create_user(
            username=username,
            email=kwargs.pop("email", f"{username}@mail.ru"),
            password=kwargs.pop("password", PASSWORD),
            **kwargs,
        )

    return factory


@pytest.fixture
def user(make_user: Callable[..., Any]) -> Any:
    return make_user()


@pytest.fixture
def other_user(make_user: Callable[..., Any]) -> Any:
    return make_user(username="stranger")


@pytest.fixture
def logged_client(client: Client, user: Any) -> Client:
    """Клиент, который уже вошёл как ``user``."""
    client.force_login(user)
    return client


@pytest.fixture
def staff_user(make_user: Callable[..., Any]) -> Any:
    """Сотрудник без прав на модели.

    ``is_staff`` открывает дверь в админку, но списки моделей Django
    дополнительно закрывает правами ``view_*``. Такой пользователь видит
    дашборд статистики (там хватает ``staff_member_required``), но
    в список заказов не попадёт — это удобно для проверки прав.
    """
    return make_user(username="manager", is_staff=True)


@pytest.fixture
def admin_user(make_user: Callable[..., Any]) -> Any:
    """Администратор: сотрудник с полными правами на все модели."""
    return make_user(username="root", is_staff=True, is_superuser=True)


@pytest.fixture
def admin_client(client: Client, admin_user: Any) -> Client:
    """Клиент, вошедший в админку под администратором."""
    client.force_login(admin_user)
    return client


# ---------------------------------------------------------------------------
# Корзина
# ---------------------------------------------------------------------------
@pytest.fixture
def add_to_cart(client: Client) -> Callable[..., Any]:
    """Кладёт товар в корзину настоящим POST — как это делает браузер."""

    def factory(product: Product, quantity: int = 1) -> Any:
        url = reverse("orders:cart-add", args=[product.slug])
        return client.post(url, {"quantity": quantity})

    return factory


@pytest.fixture
def session_cart(client: Client) -> Callable[[], Cart]:
    """Текущая корзина сессии.

    ``client.session`` после каждого запроса содержит уже сохранённые
    данные, поэтому новая ``Cart`` каждый раз читает свежее состояние.
    """

    class _Request:
        """Минимальная замена HttpRequest: Cart нужен только ``.session``."""

        def __init__(self, session: Any) -> None:
            self.session = session

    def factory() -> Cart:
        # cast: Cart нужен только .session, но по типу он ждёт HttpRequest.
        return Cart(cast("HttpRequest", _Request(client.session)))

    return factory


# ---------------------------------------------------------------------------
# Заказы: чтобы можно было оставлять отзывы
# ---------------------------------------------------------------------------
@pytest.fixture
def make_order(user: Any) -> Callable[..., Order]:
    """Создаёт заказ сразу с одной позицией."""

    def factory(
        product: Product,
        quantity: int = 1,
        status: str = Order.Status.DELIVERED,
        order_user: Any | None = None,
    ) -> Order:
        order = Order.objects.create(
            user=order_user or user,
            status=status,
            total_price=product.price * quantity,
            payment_method=Order.PaymentMethod.CARD_ONLINE,
            contact_name="Иван",
            contact_phone="+7 999 000-11-22",
            contact_email="buyer@mail.ru",
            shipping_address="Москва, ул. Тестовая, 1",
        )
        OrderItem.objects.create(
            order=order,
            product=product,
            product_name=product.name,
            price=product.price,
            quantity=quantity,
        )
        return order

    return factory


# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------
@pytest.fixture
def api_client() -> APIClient:
    """Клиент DRF: умеет ``.get/post/patch/delete`` и ``.force_authenticate``."""
    return APIClient()


@pytest.fixture
def auth_api_client(user: Any) -> APIClient:
    """Свой клиент API, авторизованный без токена.

    ``force_authenticate`` подменяет аутентификацию целиком — удобно, когда
    тест про права и логику, а не про выпуск JWT (для токенов есть
    отдельный тест с настоящим логином).

    Клиент создаётся новый, а не берётся из фикстуры ``api_client``:
    ``force_authenticate`` меняет объект на месте, и «анонимный» клиент
    в том же тесте оказался бы уже авторизованным.
    """
    client = APIClient()
    client.force_authenticate(user=user)
    return client
