"""Регистрация моделей заказов в админке."""

from __future__ import annotations

from django.contrib import admin

from orders.models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    """Позиции заказа внутри карточки заказа."""

    model = OrderItem
    extra = 0
    fields = ("product", "product_name", "price", "quantity")
    readonly_fields = ("product_name",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "total_price", "payment_method", "created_at")
    list_filter = ("status", "payment_method", "created_at")
    search_fields = ("id", "user__username", "user__email", "contact_email", "contact_phone")
    list_select_related = ("user",)
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    inlines = (OrderItemInline,)


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product_name", "price", "quantity")
    search_fields = ("order__id", "product_name")
    list_select_related = ("order", "product")
