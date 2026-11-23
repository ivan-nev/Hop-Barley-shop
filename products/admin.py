"""Регистрация моделей каталога в админке.

Расширенная аналитика (агрегаты, кастомные действия) добавляется отдельно.
"""

from __future__ import annotations

from django.contrib import admin

from products.models import Category, Product, ProductImage


class ProductImageInline(admin.TabularInline):
    """Галерея изображений прямо на странице товара."""

    model = ProductImage
    extra = 1
    fields = ("image", "alt", "is_main", "position")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "parent", "created_at")
    list_filter = ("parent",)
    search_fields = ("name", "slug")
    list_select_related = ("parent",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "stock", "is_active", "created_at")
    list_editable = ("price", "stock", "is_active")
    list_filter = ("is_active", "category")
    search_fields = ("name", "slug", "description")
    list_select_related = ("category",)
    readonly_fields = ("created_at", "updated_at")
    inlines = (ProductImageInline,)


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "is_main", "position", "created_at")
    list_filter = ("is_main",)
    search_fields = ("product__name", "alt")
