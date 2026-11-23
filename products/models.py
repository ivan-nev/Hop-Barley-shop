"""Модели каталога: категории, товары и галереи изображений."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Avg, Count, Q
from django.urls import reverse

from products.utils import unique_slugify


class CategoryQuerySet(models.QuerySet):
    """Дополнительные методы выборки категорий."""

    def roots(self) -> CategoryQuerySet:
        """Только категории верхнего уровня (без родителя)."""
        return self.filter(parent__isnull=True)

    def with_products_count(self) -> CategoryQuerySet:
        """Аннотирует количество активных товаров в категории."""
        return self.annotate(
            products_count=Count("products", filter=Q(products__is_active=True))
        )


class Category(models.Model):
    """Категория товаров. Поддерживает вложенность через ``parent``."""

    name = models.CharField("название", max_length=100)
    slug = models.SlugField("slug", max_length=255, unique=True, blank=True)
    parent = models.ForeignKey(
        "self",
        verbose_name="родительская категория",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    created_at = models.DateTimeField("создано", auto_now_add=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    objects = CategoryQuerySet.as_manager()

    class Meta:
        verbose_name = "категория"
        verbose_name_plural = "категории"
        ordering = ("name",)
        indexes = [
            models.Index(fields=["parent", "name"], name="category_parent_name_idx"),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Автоматически заполняет slug, если он не задан."""
        if not self.slug:
            self.slug = unique_slugify(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Ссылка на каталог с фильтром по этой категории."""
        return f"{reverse('products:product-list')}?category={self.slug}"

    def __str__(self) -> str:
        if self.parent_id:
            return f"{self.parent} / {self.name}"
        return self.name


class ProductQuerySet(models.QuerySet):
    """Дополнительные методы выборки товаров."""

    def active(self) -> ProductQuerySet:
        """Только товары, доступные к показу в каталоге."""
        return self.filter(is_active=True)

    def available(self) -> ProductQuerySet:
        """Только активные товары, которые есть в наличии."""
        return self.filter(is_active=True, stock__gt=0)

    def with_category(self) -> ProductQuerySet:
        """Подгружает категорию одним запросом (убирает N+1)."""
        return self.select_related("category")

    def with_rating(self) -> ProductQuerySet:
        """Аннотирует средний рейтинг и количество отзывов."""
        return self.annotate(
            rating_avg=Avg("reviews__rating"),
            reviews_count=Count("reviews", distinct=True),
        )


class Product(models.Model):
    """Товар каталога."""

    name = models.CharField("название", max_length=255)
    slug = models.SlugField("slug", max_length=255, unique=True, blank=True)
    description = models.TextField("описание")
    price = models.DecimalField(
        "цена",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    category = models.ForeignKey(
        Category,
        verbose_name="категория",
        on_delete=models.PROTECT,
        related_name="products",
    )
    image = models.ImageField(
        "главное изображение",
        upload_to="products/",
        blank=True,
        null=True,
    )
    is_active = models.BooleanField("активен", default=True, db_index=True)
    stock = models.PositiveIntegerField(
        "остаток",
        default=0,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField("создано", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        verbose_name = "товар"
        verbose_name_plural = "товары"
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=["is_active", "category", "price"],
                name="product_active_cat_price_idx",
            ),
            models.Index(
                fields=["is_active", "-created_at"],
                name="product_active_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="product_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(stock__gte=0),
                name="product_stock_non_negative",
            ),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Автоматически заполняет slug, если он не задан."""
        if not self.slug:
            self.slug = unique_slugify(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Ссылка на страницу товара."""
        return reverse("products:product-detail", kwargs={"slug": self.slug})

    @property
    def in_stock(self) -> bool:
        """Есть ли товар в наличии."""
        return self.stock > 0

    @property
    def is_available(self) -> bool:
        """Можно ли купить товар прямо сейчас."""
        return self.is_active and self.in_stock

    def __str__(self) -> str:
        return self.name


class ProductImage(models.Model):
    """Дополнительное изображение товара (галерея)."""

    product = models.ForeignKey(
        Product,
        verbose_name="товар",
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField("изображение", upload_to="products/gallery/")
    alt = models.CharField("alt-текст", max_length=255, blank=True)
    is_main = models.BooleanField("главное", default=False)
    position = models.PositiveSmallIntegerField("позиция", default=0)
    created_at = models.DateTimeField("создано", auto_now_add=True)

    class Meta:
        verbose_name = "изображение товара"
        verbose_name_plural = "изображения товаров"
        ordering = ("position", "id")
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(is_main=True),
                name="unique_main_image_per_product",
            ),
        ]

    def __str__(self) -> str:
        return f"Изображение #{self.pk} для «{self.product}»"
