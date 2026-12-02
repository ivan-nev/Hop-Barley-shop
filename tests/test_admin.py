"""Тесты админки: аналитический дашборд, массовые действия, списки.

Блок «Админка и аналитика» в ТЗ стоит 10 баллов, а до сих пор проверялся
только руками: ни один тест не заходил в ``/admin/``. Здесь закрыты обе
половины — цифры дашборда и действия, которые меняют данные пачкой.

Почему тесты идут через HTTP, а не вызывают методы напрямую: админка —
это обычные вьюхи Django, и половина ошибок живёт в правах доступа,
фильтрах и разборе POST. Прямой вызов ``admin.mark_paid(...)`` такие
ошибки не поймает.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any, Callable

import pytest
from django.contrib.messages import get_messages
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from orders.models import Order
from products.models import Product
from reviews.models import Review

pytestmark = pytest.mark.django_db


def dashboard_url() -> str:
    return reverse("admin-statistics")


def run_action(client: Client, url: str, action: str, objects: list[Any]) -> Any:
    """Отправляет массовое действие так же, как это делает форма админки.

    Админка не делает по запросу на каждый объект: форма присылает имя
    действия и список галочек, а сервер обрабатывает весь QuerySet.
    """
    data = {
        "action": action,
        "_selected_action": [str(obj.pk) for obj in objects],
        "index": "0",
    }
    return client.post(url, data, follow=False)


def messages_of(response: Any) -> list[str]:
    """Тексты сообщений, которые админка показала после действия."""
    return [str(message) for message in get_messages(response.wsgi_request)]


def queries_for(client: Client, url: str) -> int:
    """Сколько запросов к базе делает страница."""
    with CaptureQueriesContext(connection) as captured:
        client.get(url)
    return len(captured)


# ---------------------------------------------------------------------------
# Доступ
# ---------------------------------------------------------------------------
def test_dashboard_is_closed_for_anonymous(client: Client) -> None:
    """Гость отправляется на форму входа админки, а не видит выручку."""
    response = client.get(dashboard_url())

    assert response.status_code == 302
    assert reverse("admin:login") in response["Location"]


def test_dashboard_is_closed_for_regular_buyer(client: Client, user: Any) -> None:
    """Покупатель с аккаунтом — не сотрудник, значит и ему нельзя."""
    client.force_login(user)

    response = client.get(dashboard_url())

    assert response.status_code == 302
    assert reverse("admin:login") in response["Location"]


def test_dashboard_opens_for_staff(admin_client: Client) -> None:
    response = admin_client.get(dashboard_url())

    assert response.status_code == 200
    assert response.context["title"] == "Статистика магазина"


def test_staff_without_model_permissions_cannot_open_order_list(
    client: Client,
    staff_user: Any,
) -> None:
    """``is_staff`` пускает в админку, но не даёт прав на чужие модели.

    Django проверяет права ``view_order`` у каждого списка. Сотрудник без
    них получает 403 — и это правильно: статус «сотрудник» сам по себе
    ничего не разрешает.
    """
    client.force_login(staff_user)

    response = client.get(reverse("admin:orders_order_changelist"))

    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Цифры дашборда
# ---------------------------------------------------------------------------
def test_dashboard_excludes_cancelled_orders_from_revenue(
    admin_client: Client,
    make_order: Callable[..., Order],
    make_product: Callable[..., Product],
) -> None:
    """Отменённый заказ денег не приносит: он не должен попадать в выручку.

    Проверяем сразу три величины из одного запроса: сумму, количество
    и средний чек. Если сломается любая, тест покажет какая.
    """
    beer = make_product(name="Лагер", price="100.00")
    stout = make_product(name="Стаут", price="250.00")
    make_order(beer, quantity=2, status=Order.Status.PAID)  # 200
    make_order(stout, quantity=1, status=Order.Status.DELIVERED)  # 250
    make_order(beer, quantity=5, status=Order.Status.CANCELLED)  # 500 — мимо

    response = admin_client.get(dashboard_url())

    assert response.context["revenue"] == Decimal("450.00")
    assert response.context["orders_count"] == 2
    assert response.context["average_check"] == Decimal("225.00")


def test_dashboard_top_products_sorted_by_money_not_quantity(
    admin_client: Client,
    make_order: Callable[..., Order],
    make_product: Callable[..., Product],
) -> None:
    """Топ считается по выручке: три дешёвых товара не обгоняют один дорогой."""
    cheap = make_product(name="Чипсы", price="100.00")
    pricey = make_product(name="Виски", price="250.00")
    make_order(cheap, quantity=3, status=Order.Status.SHIPPED)  # 300
    make_order(pricey, quantity=1, status=Order.Status.SHIPPED)  # 250

    response = admin_client.get(dashboard_url())
    top = list(response.context["top_products"])

    assert [row["product_name"] for row in top] == ["Чипсы", "Виски"]
    assert top[0]["items_sold"] == 3
    assert top[0]["revenue"] == Decimal("300.00")


def test_dashboard_separates_revenue_for_last_30_days(
    admin_client: Client,
    make_order: Callable[..., Order],
    make_product: Callable[..., Product],
) -> None:
    """Старый заказ входит в общую выручку, но не в «за 30 дней».

    ``created_at`` ставится через ``auto_now_add``, поэтому дату сдвигаем
    в базе — ровно так же, как это сделало бы время.
    """
    product = make_product(price="100.00")
    old_order = make_order(product, quantity=1, status=Order.Status.PAID)
    fresh_order = make_order(product, quantity=2, status=Order.Status.PAID)
    Order.objects.filter(pk=old_order.pk).update(
        created_at=timezone.now() - timedelta(days=60),
    )

    response = admin_client.get(dashboard_url())

    assert response.context["revenue"] == Decimal("300.00")
    assert response.context["recent_revenue"] == Decimal("200.00")
    assert fresh_order.pk


def test_dashboard_status_shares_add_up_to_hundred(
    admin_client: Client,
    make_order: Callable[..., Order],
    make_product: Callable[..., Product],
) -> None:
    """Доли статусов считаются от всех заказов и дают ровно 100 %."""
    product = make_product()
    make_order(product, status=Order.Status.PENDING)
    make_order(product, status=Order.Status.PAID)
    make_order(product, status=Order.Status.CANCELLED)
    make_order(product, status=Order.Status.CANCELLED)

    response = admin_client.get(dashboard_url())
    rows = {row["value"]: row for row in response.context["status_rows"]}

    assert rows[Order.Status.CANCELLED]["total"] == 2
    assert rows[Order.Status.CANCELLED]["share"] == 50.0
    assert rows[Order.Status.PENDING]["share"] == 25.0
    assert rows[Order.Status.DELIVERED]["total"] == 0
    assert sum(row["share"] for row in rows.values()) == pytest.approx(100.0)


def test_dashboard_without_orders_shows_zeroes(admin_client: Client) -> None:
    """Пустой магазин рисует нули, а не падает на делении на ноль."""
    response = admin_client.get(dashboard_url())

    assert response.context["revenue"] == Decimal("0.00")
    assert response.context["orders_count"] == 0
    assert response.context["recent_revenue"] == Decimal("0.00")
    assert sum(row["share"] for row in response.context["status_rows"]) == 0


# ---------------------------------------------------------------------------
# Списки админки: колонки, фильтры, поиск
# ---------------------------------------------------------------------------
def test_order_list_does_not_run_query_per_row(
    admin_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Колонка «позиций» берётся из аннотации, а не запросом на каждую строку.

    Точное число запросов проверять нельзя: оно зависит от версии Django,
    кэша прав и сессий. Зато у N+1 есть безошибочный признак — стоимость
    страницы растёт вместе с числом строк. Поэтому сравниваем «одна строка»
    и «шесть строк»: число запросов обязано совпасть.
    """
    url = reverse("admin:orders_order_changelist")
    make_order(product, quantity=2)
    admin_client.get(url)  # прогрев: сессия и права уже в кэше
    with_one_row = queries_for(admin_client, url)

    for _ in range(5):
        make_order(product, quantity=2)
    with_six_rows = queries_for(admin_client, url)

    response = admin_client.get(url)
    row = response.context["cl"].result_list[0]
    assert with_six_rows == with_one_row
    assert row.items_count == 1


def test_order_list_filters_by_status_and_searches_by_username(
    admin_client: Client,
    make_order: Callable[..., Order],
    make_product: Callable[..., Product],
) -> None:
    """Фильтр слева и поиск сверху работают по тем полям, что объявлены."""
    product = make_product()
    pending = make_order(product, status=Order.Status.PENDING)
    delivered = make_order(product, status=Order.Status.DELIVERED)

    filtered = admin_client.get(
        reverse("admin:orders_order_changelist"),
        {"status__exact": Order.Status.PENDING},
    )
    found = admin_client.get(
        reverse("admin:orders_order_changelist"),
        {"q": delivered.user.username},
    )

    assert list(filtered.context["cl"].result_list) == [pending]
    assert delivered in list(found.context["cl"].result_list)


def test_product_list_shows_sold_quantity(
    admin_client: Client,
    make_order: Callable[..., Order],
    make_product: Callable[..., Product],
) -> None:
    """Колонка «продано» суммирует только состоявшиеся заказы."""
    product = make_product(name="Портер")
    make_order(product, quantity=2, status=Order.Status.PAID)
    make_order(product, quantity=3, status=Order.Status.CANCELLED)

    response = admin_client.get(reverse("admin:products_product_changelist"))
    row = response.context["cl"].result_list[0]

    assert row.sold_quantity == 2


# ---------------------------------------------------------------------------
# Массовые действия
# ---------------------------------------------------------------------------
def test_action_mark_paid_touches_only_pending_orders(
    admin_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """«Отметить оплаченными» меняет ожидающие и честно сообщает о пропуске."""
    pending = make_order(product, status=Order.Status.PENDING)
    delivered = make_order(product, status=Order.Status.DELIVERED)

    response = run_action(
        admin_client,
        reverse("admin:orders_order_changelist"),
        "mark_paid",
        [pending, delivered],
    )

    pending.refresh_from_db()
    delivered.refresh_from_db()
    assert pending.status == Order.Status.PAID
    assert delivered.status == Order.Status.DELIVERED
    assert "Оплачено заказов: 1" in messages_of(response)[0]
    assert "Пропущено: 1" in messages_of(response)[0]


def test_action_mark_shipped_requires_paid_status(
    admin_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Отправить можно только оплаченный заказ — правило бизнес-логики."""
    pending = make_order(product, status=Order.Status.PENDING)
    paid = make_order(product, status=Order.Status.PAID)

    run_action(
        admin_client,
        reverse("admin:orders_order_changelist"),
        "mark_shipped",
        [pending, paid],
    )

    pending.refresh_from_db()
    paid.refresh_from_db()
    assert paid.status == Order.Status.SHIPPED
    assert pending.status == Order.Status.PENDING


def test_action_cancel_orders_skips_shipped(
    admin_client: Client,
    make_order: Callable[..., Order],
    product: Product,
) -> None:
    """Уехавший заказ отменить нельзя, ожидающий и оплаченный — можно."""
    pending = make_order(product, status=Order.Status.PENDING)
    paid = make_order(product, status=Order.Status.PAID)
    shipped = make_order(product, status=Order.Status.SHIPPED)

    run_action(
        admin_client,
        reverse("admin:orders_order_changelist"),
        "cancel_orders",
        [pending, paid, shipped],
    )

    for order in (pending, paid):
        order.refresh_from_db()
        assert order.status == Order.Status.CANCELLED
    shipped.refresh_from_db()
    assert shipped.status == Order.Status.SHIPPED


def test_product_actions_switch_is_active(
    admin_client: Client,
    make_product: Callable[..., Product],
) -> None:
    """Снять с продажи и вернуть обратно — два действия, обратных друг другу."""
    product = make_product()
    changelist = reverse("admin:products_product_changelist")

    run_action(admin_client, changelist, "deactivate", [product])
    product.refresh_from_db()
    assert product.is_active is False

    run_action(admin_client, changelist, "activate", [product])
    product.refresh_from_db()
    assert product.is_active is True


def test_review_actions_publish_and_hide(
    admin_client: Client,
    make_order: Callable[..., Order],
    product: Product,
    user: Any,
) -> None:
    """Модерация отзывов: скрытие обратимо, запись не удаляется.

    Отзыв создаём после покупки: модель проверяет это правило в ``clean``
    и не даст сохранить отзыв «из ниоткуда».
    """
    make_order(product, status=Order.Status.DELIVERED, order_user=user)
    review = Review.objects.create(
        product=product,
        user=user,
        rating=2,
        comment="Не моё.",
        is_published=True,
    )
    changelist = reverse("admin:reviews_review_changelist")

    run_action(admin_client, changelist, "unpublish", [review])
    review.refresh_from_db()
    assert review.is_published is False

    run_action(admin_client, changelist, "publish", [review])
    review.refresh_from_db()
    assert review.is_published is True
    assert Review.objects.count() == 1


# ---------------------------------------------------------------------------
# Шаблонные мелочи админки: плашки и счётчики
# ---------------------------------------------------------------------------
def test_rating_badge_colors_three_levels() -> None:
    """Оценка красится по порогам: 4–5 зелёная, 3 жёлтая, 1–2 красная.

    Метод получает объект модели, база ему не нужна — поэтому тест без
    ``admin_client``: проверяем чистую функцию оформления.
    """
    from django.contrib import admin as django_admin

    from reviews.admin import ReviewAdmin

    # Берём настоящий класс админки, а не запись из реестра: у реестра
    # тип ModelAdmin[Any], и mypy не знает про наш метод оформления.
    admin_instance = ReviewAdmin(Review, django_admin.site)

    for rating, color in ((5, "#e9f7ec"), (3, "#fff7e6"), (1, "#fdecec")):
        markup = admin_instance.rating_badge(Review(rating=rating))
        assert color in markup
        assert f"{rating}/5" in markup


def test_category_list_counts_only_own_products(
    admin_client: Client,
    make_product: Callable[..., Product],
    category: Any,
    child_category: Any,
) -> None:
    """«Пиво» показывает 0, «Светлое» — 1: счётчик не суммирует подкатегории.

    Это осознанное решение: иначе фильтр каталога по родителю и колонка
    в админке показывали бы разные числа.
    """
    make_product(product_category=child_category)

    response = admin_client.get(reverse("admin:products_category_changelist"))
    counts = {row.name: row.products_count for row in response.context["cl"].result_list}

    assert counts[category.name] == 0
    assert counts[child_category.name] == 1
