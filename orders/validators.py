"""Проверки, общие для формы заказа и REST API.

Форма (``orders.forms.CheckoutForm``) и сериализатор
(``api.serializers.OrderCreateSerializer``) проверяют одни и те же данные.
Если правило написать дважды, одна из копий рано или поздно отстанет —
поэтому оно живёт здесь.
"""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError

#: Минимум цифр в номере: «+7 (999) 123-45-67» проходит, «12345» — нет.
MIN_PHONE_DIGITS = 10

#: Всё, что не цифра.
NON_DIGIT_RE = re.compile(r"\D")


def normalize_phone(value: str) -> str:
    """Оставляет от номера только цифры: ``+7 (999) 12`` -> ``799912``.

    :param value: телефон в любом виде.
    :return: строка из одних цифр.
    """
    return NON_DIGIT_RE.sub("", value)


def validate_phone(value: str) -> str:
    """Проверяет, что в телефоне достаточно цифр.

    Возвращает строку **как её ввёл человек**: в заказе телефон должен
    выглядеть привычно, а не как набор цифр.

    :param value: телефон из формы или JSON.
    :return: исходная строка, если проверка прошла.
    :raises ValidationError: если цифр меньше :data:`MIN_PHONE_DIGITS`.
    """
    if len(normalize_phone(value)) < MIN_PHONE_DIGITS:
        raise ValidationError("Укажите номер телефона")
    return value
