"""Админка каталога: товары, категории, изображения.

Шаг 9: к обычному списку добавляются массовые действия и колонка
«продано» — она считается аннотацией, одним запросом на весь список.
"""

from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import Q, QuerySet, Sum
from django.http import HttpRequest

from orders.models import Order
from products.models import Category, Product, ProductImage

# Статусы, в которых заказ считается состоявшимся: отменённые не в счёт.
SOLD_ORDER_STATUSES = [
    Order.Status.PAID,
    Order.Status.SHIPPED,
    Order.Status.DELIVERED,
]


class ProductImageInline(admin.TabularInline):
    """Галерея изображений прямо на странице товара."""

    model = ProductImage
    extra = 1
    fields = ("image", "alt", "is_main", "position")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "parent", "products_count", "created_at")
    list_filter = ("parent",)
    search_fields = ("name", "slug")
    list_select_related = ("parent",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="товаров")
    def products_count(self, obj: Category) -> int:
        # Для категорий отдельного списка запросов немного, поэтому
        # обходимся без аннотации: категорий в магазине десятки.
        return obj.products.count()


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "price",
        "stock",
        "sold_quantity",
        "is_active",
        "created_at",
    )
    list_editable = ("price", "stock", "is_active")
    list_filter = ("is_active", "category")
    search_fields = ("name", "slug", "description")
    list_select_related = ("category",)
    readonly_fields = ("created_at", "updated_at")
    inlines = (ProductImageInline,)
    actions = ("activate", "deactivate")

    def get_queryset(self, request: HttpRequest) -> QuerySet[Product]:
        # filter= внутри агрегата — это SQL-аналог «SUM(...) WHERE статус
        # не отменён». Один запрос на весь список вместо COUNT на строку.
        return (
            super()
            .get_queryset(request)
            .annotate(
                sold_quantity=Sum(
                    "order_items__quantity",
                    filter=Q(order_items__order__status__in=SOLD_ORDER_STATUSES),
                ),
            )
        )

    @admin.display(description="продано, шт.", ordering="sold_quantity")
    def sold_quantity(self, obj: Product) -> int:
        # None у товаров, которые ещё не покупали: Sum по пустому набору.
        return obj.sold_quantity or 0

    @admin.action(description="Снять с продажи")
    def deactivate(self, request: HttpRequest, queryset: QuerySet[Product]) -> None:
        updated = queryset.filter(is_active=True).update(is_active=False)
        self.message_user(
            request,
            f"Снято с продажи: {updated}.",
            messages.SUCCESS if updated else messages.WARNING,
        )

    @admin.action(description="Вернуть в продажу")
    def activate(self, request: HttpRequest, queryset: QuerySet[Product]) -> None:
        updated = queryset.filter(is_active=False).update(is_active=True)
        self.message_user(
            request,
            f"Возвращено в продажу: {updated}.",
            messages.SUCCESS if updated else messages.WARNING,
        )
        # Нюанс: товар с stock == 0 можно вернуть в продажу, но купить
        # его всё равно нельзя — корзина проверяет остаток. Если нужно
        # жёстче, добавь в фильтр stock__gt=0 и объясни менеджеру почему.


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "is_main", "position", "created_at")
    list_filter = ("is_main",)
    search_fields = ("product__name", "alt")
