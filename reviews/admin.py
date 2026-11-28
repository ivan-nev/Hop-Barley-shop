"""Админка отзывов: модерация пачкой и подсветка оценки."""

from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html

from reviews.models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """Отзывы: публикация/скрытие пачкой, фильтры по оценке и статусу."""

    list_display = ("product", "user", "rating_badge", "is_published", "created_at")
    list_filter = ("rating", "is_published", "created_at")
    list_editable = ("is_published",)
    search_fields = ("product__name", "user__username", "comment")
    list_select_related = ("product", "user")
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 30
    actions = ("publish", "unpublish")

    @admin.display(description="оценка", ordering="rating")
    def rating_badge(self, obj: Review) -> str:
        """Оценка плашкой: скупой отзыв видно в списке сразу."""
        if obj.rating >= 4:
            background, color = "#e9f7ec", "#1d6b32"
        elif obj.rating == 3:
            background, color = "#fff7e6", "#8a5a00"
        else:
            background, color = "#fdecec", "#a11d1d"
        return format_html(
            '<span style="display:inline-block;min-width:1.5em;text-align:center;'
            'padding:2px 6px;border-radius:6px;background:{};color:{}">{}/5</span>',
            background,
            color,
            obj.rating,
        )

    @admin.action(description="Опубликовать отзывы")
    def publish(self, request: HttpRequest, queryset: QuerySet[Review]) -> None:
        updated = queryset.filter(is_published=False).update(is_published=True)
        self.message_user(
            request,
            f"Опубликовано: {updated}.",
            messages.SUCCESS if updated else messages.WARNING,
        )

    @admin.action(description="Скрыть отзывы")
    def unpublish(self, request: HttpRequest, queryset: QuerySet[Review]) -> None:
        updated = queryset.filter(is_published=True).update(is_published=False)
        self.message_user(
            request,
            f"Скрыто: {updated}.",
            messages.SUCCESS if updated else messages.WARNING,
        )
        # Скрытие, а не удаление — правильный дефолт для модерации:
        # отзыв можно вернуть, а история не теряется.
