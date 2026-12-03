"""Модель отзывов о товарах."""

from __future__ import annotations

from typing import Any

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from products.models import Product
from users.models import User


class Review(models.Model):
    """Отзыв пользователя о товаре.

    Оставить отзыв можно после оформления заказа с этим товаром — правило
    проверяется в :meth:`clean` и в :mod:`reviews.services`.
    """

    product = models.ForeignKey(
        Product,
        verbose_name="товар",
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    user = models.ForeignKey(
        User,
        verbose_name="пользователь",
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        "оценка",
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField("комментарий", blank=True)
    is_published = models.BooleanField("опубликован", default=True)
    created_at = models.DateTimeField("создано", auto_now_add=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "отзыв"
        verbose_name_plural = "отзывы"
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=["product", "-created_at"],
                name="review_product_created_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "user"],
                name="unique_review_per_user",
            ),
            models.CheckConstraint(
                condition=Q(rating__gte=1) & Q(rating__lte=5),
                name="review_rating_between_1_and_5",
            ),
        ]

    def clean(self) -> None:
        """Проверяет, что пользователь действительно заказывал товар."""
        super().clean()
        if not self._state.adding or not self.user_id or not self.product_id:
            return

        # Локальный импорт, чтобы не создавать цикл между приложениями.
        from reviews.services import can_review

        if not can_review(self.user, self.product):
            raise ValidationError(
                {
                    "product": (
                        "Оставить отзыв можно после оформления заказа "
                        "с этим товаром."
                    )
                }
            )

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Проверяет бизнес-правило перед сохранением нового отзыва."""
        if self._state.adding:
            self.full_clean(validate_unique=False, validate_constraints=False)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.product} — {self.rating}/5 от {self.user}"
