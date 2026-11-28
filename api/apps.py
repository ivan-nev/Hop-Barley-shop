"""Конфигурация приложения ``api``.

Своих моделей у приложения нет: это слой представления над ``products``,
``orders``, ``reviews`` и ``users``. Отдельное приложение заводим, чтобы
API-код (сериализаторы, вьюхи, схема) лежал в одном месте и не смешивался
с шаблонными вьюхами.
"""

from django.apps import AppConfig


class ApiConfig(AppConfig):
    """Настройки приложения."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "api"
    verbose_name = "REST API"
