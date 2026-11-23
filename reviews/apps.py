from django.apps import AppConfig


class ReviewsConfig(AppConfig):
    """Отзывы о товарах."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "reviews"
    verbose_name = "Отзывы"
