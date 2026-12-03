"""Контекст, который получают все шаблоны проекта."""

from __future__ import annotations

from django.http import HttpRequest

from orders.cart import cart_items_count


def cart(request: HttpRequest) -> dict[str, int]:
    """Добавляет в контекст количество товаров в корзине.

    Нужно шапке сайта: ссылка «Корзина» показывает счётчик на любой
    странице, а не только на самой корзине. Подключён в
    ``shop/settings.py`` через ``TEMPLATES["OPTIONS"]["context_processors"]``.

    :param request: текущий запрос (нужна только сессия).
    :return: ``{"cart_items_count": <штук в корзине>}``.
    """
    return {"cart_items_count": cart_items_count(request)}
