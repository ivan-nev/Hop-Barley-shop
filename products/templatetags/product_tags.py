"""Свои template-теги для каталога."""

from __future__ import annotations

from decimal import Decimal

from django import template

register = template.Library()

#: Максимальный рейтинг — столько звёзд рисуем всегда.
MAX_STARS = 5
FILLED_STAR = "★"
EMPTY_STAR = "☆"


@register.simple_tag
def stars(rating: float | Decimal | None) -> str:
    """Рисует рейтинг звёздочками: 4.3 -> «★★★★☆».

    :param rating: средняя оценка (float, Decimal) или None, если отзывов нет.
    :return: строка ровно из пяти символов «★» и «☆».
    """
    if rating is None:
        return EMPTY_STAR * MAX_STARS

    filled = int(float(rating) + 0.5)
    filled = min(MAX_STARS, max(0, filled))
    return FILLED_STAR * filled + EMPTY_STAR * (MAX_STARS - filled)
