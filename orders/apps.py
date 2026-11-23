from django.apps import AppConfig


class OrdersConfig(AppConfig):
    """Заказы и позиции заказов."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "orders"
    verbose_name = "Заказы"
