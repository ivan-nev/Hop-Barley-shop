"""Админка каталога: товары, категории, изображения.

Шаг 9: к обычному списку добавляются массовые действия и колонка
«продано» — она считается аннотацией, одним запросом на весь список.
"""

from __future__ import annotations

from typing import cast

from django.contrib import admin, messages
from django.db.models import Q, QuerySet, Sum
from django.http import HttpRequest

from orders.models import Order
from products.models import (
    Category,
    CategoryQuerySet,
    Product,
    ProductImage,
)

# Статусы, в которых заказ считается состоявшимся: отменённые не в счёт.
SOLD_ORDER_STATUSES = [
    Order.Status.PAID,
    Order.Status.SHIPPED,
    Order.Status.DELIVERED,
]


class CategoryFilter(admin.RelatedFieldListFilter):
    """Фильтр по ссылке на категорию без N+1.

    Стандартный RelatedFieldListFilter строит подписи через
    Category.__str__, а он показывает «родитель / имя» — то есть
    на каждую категорию в выпадающем списке уходит отдельный запрос
    за родителем. Здесь выбираем категории с select_related:
    один запрос вместо десятков. Класс годится и для фильтра «категория»
    у товаров, и для фильтра «родительская категория» у категорий.
    """

    def field_choices(self, field, request, model_admin):  # noqa: ANN001
        queryset = Category.objects.select_related("parent").order_by("name")
        return [(category.pk, str(category)) for category in queryset]


class ProductImageInline(admin.TabularInline):
    """Галерея изображений прямо на странице товара."""

    model = ProductImage
    extra = 1
    fields = ("image", "alt", "is_main", "position")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "parent", "products_count", "created_at")
    list_filter = (("parent", CategoryFilter),)
    search_fields = ("name", "slug")
    list_select_related = ("parent",)
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request: HttpRequest) -> QuerySet[Category]:
        # Считаем товары аннотацией: иначе на каждую строку списка уходил
        # бы отдельный COUNT (классический N+1 на «дешёвой» странице).
        # cast — только для mypy: менеджер вернёт именно CategoryQuerySet,
        # но стабы Django видят обычный QuerySet и не знают наших методов.
        queryset = cast(CategoryQuerySet, super().get_queryset(request))
        return queryset.with_products_count()

    @admin.display(description="товаров (без подкатегорий)", ordering="products_count")
    def products_count(self, obj: Category) -> int:
        # Метод оставлен, чтобы колонку можно было сортировать: DRF-админка
        # берёт значение отсюда, а не из аннотации напрямую.
        return obj.products_count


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
    list_filter = ("is_active", ("category", CategoryFilter))
    search_fields = ("name", "slug", "description")
    # category__parent — потому что Category.__str__ показывает
    # «родитель / имя»: без этого на каждую строку списка был бы запрос.
    list_select_related = ("category", "category__parent")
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
