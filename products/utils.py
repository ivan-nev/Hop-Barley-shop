"""Вспомогательные функции приложения ``products``."""

from __future__ import annotations

from django.db import models
from django.utils.text import slugify


def unique_slugify(
    instance: models.Model,
    value: str,
    *,
    field_name: str = "slug",
    max_length: int = 255,
) -> str:
    """Возвращает уникальный slug для ``instance`` на основе ``value``.

    Если slug уже занят другой записью той же модели, добавляется числовой
    суффикс: ``chai``, ``chai-2``, ``chai-3`` и т.д.

    :param instance: несохранённый или сохраняемый объект модели.
    :param value: исходная строка (обычно название).
    :param field_name: имя slug-поля в модели.
    :param max_length: максимальная длина slug-поля.
    :return: уникальный для модели slug.
    """
    base = slugify(value, allow_unicode=True)[:max_length]
    if not base:
        base = instance._meta.model_name

    model = type(instance)
    queryset = model._default_manager.exclude(pk=instance.pk)

    slug = base
    counter = 2
    while queryset.filter(**{field_name: slug}).exists():
        suffix = f"-{counter}"
        slug = f"{base[: max_length - len(suffix)]}{suffix}"
        counter += 1

    return slug
