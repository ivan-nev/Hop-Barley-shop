from django.apps import AppConfig


class UsersConfig(AppConfig):
    """Пользователи, аутентификация и личный кабинет."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "users"
    verbose_name = "Пользователи"
