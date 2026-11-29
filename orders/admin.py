"""Админка заказов: колонки, фильтры, массовые действия и аналитика.

Шаг 9 — «Админ-панель». Здесь три темы сразу:

* **Кастомизация списков** — свои колонки (``status_badge``, ``items_count``),
  ``@admin.display``, ``ordering`` в колонке.
* **Массовые действия** (``actions``) — обработка ``queryset`` целиком,
  без Python-цикла по объектам.
* **Отсутствие N+1** — аннотации в ``get_queryset`` вместо запросов
  на каждую строку таблицы.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin, messages
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from django.utils.html import format_html

from orders.models import Order, OrderItem

# Цвета плашек статуса: (фон, цвет текста). Держим словарём, а не
# цепочкой if-ов — добавится новый статус, добавится одна строка.
STATUS_COLORS: dict[str, tuple[str, str]] = {
    Order.Status.PENDING: ("#fff7e6", "#8a5a00"),
    Order.Status.PAID: ("#e8f3ff", "#0b4f8a"),
    Order.Status.SHIPPED: ("#eee9ff", "#4b2fa8"),
    Order.Status.DELIVERED: ("#e9f7ec", "#1d6b32"),
    Order.Status.CANCELLED: ("#fdecec", "#a11d1d"),
}


class OrderItemInline(admin.TabularInline):
    """Позиции заказа внутри карточки заказа."""

    model = OrderItem
    extra = 0
    fields = ("product", "product_name", "price", "quantity")
    readonly_fields = ("product_name",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """Заказы: список с плашками статусов, фильтры и массовые действия."""

    list_display = (
        "id",
        "user",
        "status_badge",
        "items_count",
        "total_price",
        "payment_method",
        "created_at",
    )
    list_filter = ("status", "payment_method", "created_at")
    search_fields = (
        "id",
        "user__username",
        "user__email",
        "contact_email",
        "contact_phone",
    )
    list_select_related = ("user",)
    readonly_fields = ("created_at", "updated_at", "total_price")
    date_hierarchy = "created_at"
    inlines = (OrderItemInline,)
    list_per_page = 25
    actions = ("mark_paid", "mark_shipped", "cancel_orders")
    fieldsets = (
        (None, {"fields": ("user", "status", "payment_method", "total_price")}),
        ("Контакты", {"fields": ("contact_name", "contact_phone", "contact_email")}),
        ("Доставка", {"fields": ("shipping_address", "comment")}),
        ("Служебное", {"fields": ("created_at", "updated_at")}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Order]:
        # Количество позиций считаем аннотацией: весь список заказов —
        # один запрос с GROUP BY, а не COUNT на каждую строку (N+1).
        return super().get_queryset(request).annotate(items_count=Count("items"))

    @admin.display(description="статус", ordering="status")
    def status_badge(self, obj: Order) -> str:
        """Цветная плашка вместо голого ``pending``.

        ``format_html`` обязателен: он экранирует подставленные значения.
        Если склеивать строку через ``f"<span>{obj.get_status_display()}</span>"``
        и включить `mark_safe`, любой текст из базы сможет вставить свой HTML.

        ``ordering="status"`` разрешает сортировку кликом по заголовку
        колонки — без него Django не знает, по какому полю сортировать
        вычисляемую колонку и просто не делает её ссылкой.
        """
        background, color = STATUS_COLORS.get(obj.status, ("#eef2f7", "#33475b"))
        return format_html(
            '<span style="display:inline-block;padding:2px 8px;'
            'border-radius:999px;background:{};color:{};white-space:nowrap">{}</span>',
            background,
            color,
            obj.get_status_display(),
        )

    @admin.display(description="позиций", ordering="items_count")
    def items_count(self, obj: Order) -> int:
        # Значение приходит из аннотации в get_queryset — без доп. запроса.
        return obj.items_count

    # --- Массовые действия -------------------------------------------------
    # actions получают не объект, а QuerySet — все отмеченные галочками
    # заказы. Поэтому обновляем одним UPDATE, а не циклом с save().
    # Побочный эффект: .update() не вызывает model.save() и сигналы.

    @admin.action(description="Отметить оплаченными")
    def mark_paid(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        updated = queryset.filter(status=Order.Status.PENDING).update(
            status=Order.Status.PAID,
        )
        skipped = queryset.count() - updated
        text = f"Оплачено заказов: {updated}."
        if skipped:
            text += f" Пропущено: {skipped} (статус уже другой)."
        self.message_user(
            request,
            text,
            messages.SUCCESS if updated else messages.WARNING,
        )

    @admin.action(description="Отметить отправленными")
    def mark_shipped(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        # Отправить можно только оплаченный заказ: «Ожидающий оплаты»
        # ещё не готов к доставке. Правило бизнес-логики, и админка
        # обязана его соблюдать — иначе статусы разъедутся с реальностью.
        updated = queryset.filter(status=Order.Status.PAID).update(
            status=Order.Status.SHIPPED,
        )
        skipped = queryset.count() - updated
        text = f"Отправлено заказов: {updated}."
        if skipped:
            text += f" Пропущено: {skipped} (не были оплачены)."
        self.message_user(
            request,
            text,
            messages.SUCCESS if updated else messages.WARNING,
        )

    @admin.action(description="Отменить заказы")
    def cancel_orders(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        # Отменять можно только то, что ещё не уехало к клиенту —
        # то же правило, что в Order.can_be_cancelled.
        cancellable = queryset.filter(
            status__in=[Order.Status.PENDING, Order.Status.PAID],
        )
        updated = cancellable.count()
        cancellable.update(status=Order.Status.CANCELLED)
        self.message_user(
            request,
            f"Отменено заказов: {updated}.",
            messages.SUCCESS if updated else messages.WARNING,
        )
        # Известное ограничение: при отмене товар не возвращается на склад.
        # В настоящем магазине отмена — транзакция «сменить статус +
        # вернуть остаток» (см. orders/services.py). Кандидат на улучшение.


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    """Позиции заказов отдельным списком — удобно искать по названию."""

    list_display = ("order", "product_name", "price", "quantity", "subtotal")
    list_filter = ("order__status",)
    search_fields = ("order__id", "product_name")
    list_select_related = ("order", "product")
    readonly_fields = ("product_name", "price", "quantity")

    @admin.display(description="сумма позиции")
    def subtotal(self, obj: OrderItem) -> Any:
        return obj.subtotal
