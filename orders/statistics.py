"""Аналитический дашборд админки: ``/admin/statistics/``.

Почему отдельная вьюха, а не страница внутри ``ModelAdmin``: дашборд
не привязан к одной модели — он считает агрегаты по заказам, позициям
и статусам сразу. Такая страница живёт рядом с админкой: тот же шаблон,
то же меню, но своя вёрстка.

Доступ закрыт ``staff_member_required`` — это тот же признак ``is_staff``,
по которому Django пускает в ``/admin/``. Обычный покупатель получит
редирект на форму входа админки.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Avg, Count, DecimalField, F, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from orders.models import Order, OrderItem

# Заказы, которые приносят деньги: всё, кроме отменённых.
REVENUE_STATUSES = [
    status for status in Order.Status.values if status != Order.Status.CANCELLED
]

DASHBOARD_DAYS = 30
TOP_PRODUCTS_LIMIT = 5
LATEST_ORDERS_LIMIT = 5


@staff_member_required
def statistics_view(request: HttpRequest) -> HttpResponse:
    """Сводка по продажам: деньги, топ товаров, статусы, последние заказы."""
    revenue_orders = Order.objects.filter(status__in=REVENUE_STATUSES)
    threshold = timezone.now() - timedelta(days=DASHBOARD_DAYS)

    # Три величины — один SQL-запрос. Отдельные count() и Sum() означали
    # бы три обращения к базе за одними и теми же строками.
    totals = revenue_orders.aggregate(
        revenue=Sum("total_price"),
        orders=Count("pk"),
        average=Avg("total_price"),
    )
    recent_revenue = revenue_orders.filter(
        created_at__gte=threshold,
    ).aggregate(total=Sum("total_price"))["total"]

    # output_field=DecimalField() обязателен: Django не выводит тип
    # произведения Decimal × Integer и падает с FieldError.
    # Группируем по product_name — это снапшот названия на момент заказа,
    # поэтому переименование товара не перемешает историю.
    top_products = (
        OrderItem.objects.filter(order__status__in=REVENUE_STATUSES)
        .values("product_name")
        .annotate(
            # Имя аннотации не должно совпадать с именем поля: annotate
            # с именем quantity перекрыл бы OrderItem.quantity, и F("quantity")
            # ниже стал бы ссылкой на агрегат — Django падает с
            # «aggregate functions cannot be nested».
            items_sold=Sum("quantity"),
            revenue=Sum(F("price") * F("quantity"), output_field=DecimalField()),
        )
        .order_by("-revenue")[:TOP_PRODUCTS_LIMIT]
    )

    # Распределение по статусам — дано как образец annotate + values.
    # Group by status: ORDER BY status, COUNT(*) в одном запросе.
    counts_by_status = {
        row["status"]: row["total"]
        for row in Order.objects.values("status").annotate(total=Count("pk"))
    }
    all_orders = sum(counts_by_status.values()) or 1  # защита от деления на 0
    status_rows = [
        {
            "value": value,
            "label": label,
            "total": counts_by_status.get(value, 0),
            "share": round(counts_by_status.get(value, 0) * 100 / all_orders, 1),
        }
        for value, label in Order.Status.choices
    ]

    latest_orders = (
        Order.objects.select_related("user").order_by("-created_at")[:LATEST_ORDERS_LIMIT]
    )

    context = {
        # each_context подкладывает site_header, available_apps, версию
        # Django и прочее, что нужно шаблонам админки (меню сверху).
        **admin.site.each_context(request),
        "title": "Статистика магазина",
        "revenue": totals["revenue"] or Decimal("0.00"),
        "orders_count": totals["orders"] or 0,
        "average_check": totals["average"] or Decimal("0.00"),
        "recent_revenue": recent_revenue or Decimal("0.00"),
        "dashboard_days": DASHBOARD_DAYS,
        "top_products": top_products,
        "status_rows": status_rows,
        "latest_orders": latest_orders,
    }
    return render(request, "admin/statistics.html", context)
