"""Регистрация отзывов в админке."""

from __future__ import annotations

from django.contrib import admin

from reviews.models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "user", "rating", "is_published", "created_at")
    list_filter = ("rating", "is_published", "created_at")
    search_fields = ("product__name", "user__username", "comment")
    list_select_related = ("product", "user")
    readonly_fields = ("created_at", "updated_at")
