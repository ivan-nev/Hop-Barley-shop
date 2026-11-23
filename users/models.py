"""Модель пользователя проекта."""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Пользователь магазина.

    Расширяет стандартного ``AbstractUser``: email обязателен и уникален
    (используется для уведомлений о заказах), добавлен телефон для связи
    при доставке.
    """

    email = models.EmailField("email", unique=True)
    phone = models.CharField("телефон", max_length=20, blank=True)

    class Meta:
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self) -> str:
        return self.get_username()
