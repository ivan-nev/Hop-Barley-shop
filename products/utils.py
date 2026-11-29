"""Вспомогательные функции приложения ``products``."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.db import models
from django.utils.text import slugify

#: Таблица транслитерации кириллицы в латиницу (упрощённый ГОСТ).
#: Латинские буквы и цифры остаются как есть.
TRANSLIT_MAP: dict[str, str] = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def transliterate(value: str) -> str:
    """Переводит кириллицу в латиницу посимвольно.

    «Планшет» -> ``Planshet``, «Чай зелёный» -> ``Chay zelyonyy``.

    :param value: исходная строка на русском.
    :return: строка из латинских букв и остальных символов без изменений.
    """
    return "".join(TRANSLIT_MAP.get(char, char) for char in value.lower())


def unique_slugify(
    instance: models.Model,
    value: str,
    *,
    field_name: str = "slug",
    max_length: int = 255,
) -> str:
    """Возвращает уникальный slug для ``instance`` на основе ``value``.

    Slug всегда латинский: кириллица сначала транслитерируется, поэтому
    адреса получаются вида ``/product/planshet/``, без процентов
    вида ``%D0%BF%D0%BB...``. Если slug уже занят другой записью той же
    модели, добавляется числовой суффикс: ``chay``, ``chay-2``, ``chay-3``.

    :param instance: несохранённый или сохраняемый объект модели.
    :param value: исходная строка (обычно название).
    :param field_name: имя slug-поля в модели.
    :param max_length: максимальная длина slug-поля.
    :return: уникальный для модели slug.
    """
    base = slugify(transliterate(value))[:max_length]
    if not base:
        base = instance._meta.model_name or "object"

    model = type(instance)
    queryset = model._default_manager.exclude(pk=instance.pk)

    slug = base
    counter = 2
    while queryset.filter(**{field_name: slug}).exists():
        suffix = f"-{counter}"
        slug = f"{base[: max_length - len(suffix)]}{suffix}"
        counter += 1

    return slug


def parse_decimal(value: str | None) -> Decimal | None:
    """Превращает значение из query-параметра в неотрицательный ``Decimal``.

    Пользователь может прислать что угодно, поэтому мусор молча
    игнорируется: некорректная цена просто не применяется как фильтр.
    Живёт здесь, а не во вьюхе: функцию используют и шаблонный каталог,
    и REST API.

    :param value: сырая строка из querystring.
    :return: ``Decimal`` или ``None``, если значение пустое либо некорректное.
    """
    if not value:
        return None
    try:
        result = Decimal(value.replace(",", ".").strip())
    except (InvalidOperation, ValueError):
        return None
    if not result.is_finite() or result < 0:
        return None
    return result
