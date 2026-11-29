"""Модели каталога: категории, товары и галереи изображений."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Avg, Count, Q
from django.urls import reverse

from products.utils import unique_slugify

#: Сколько неразрывных пробелов приходится на один уровень вложенности.
INDENT_WIDTH = 3


class CategoryQuerySet(models.QuerySet["Category"]):
    """Дополнительные методы выборки категорий."""

    def roots(self) -> CategoryQuerySet:
        """Только категории верхнего уровня (без родителя)."""
        return self.filter(parent__isnull=True)

    def with_products_count(self) -> CategoryQuerySet:
        """Аннотирует количество активных товаров **самой** категории.

        Подкатегории не учитываются: «Пиво» покажет 0, хотя товары лежат
        в «Светлое» и «Тёмное». Для фильтра каталога нужен другой метод —
        :meth:`as_tree`, он считает и вложенные товары.
        """
        return self.annotate(
            products_count=Count("products", filter=Q(products__is_active=True))
        )

    def as_tree(self) -> list[CategoryNode]:
        """Возвращает категории «деревом»: родитель, за ним его подкатегории.

        Зачем ещё один метод, если есть ``with_products_count()``:

        * ``annotate`` работает построчно, то есть считает только прямые
          товары категории. А в фильтре «Пиво (0)» выглядит как пустая
          категория, хотя внутри семь товаров — счётчик родителя должен
          включать подкатегории;
        * шаблон не умеет рекурсию по queryset, а ``<option>`` не понимает
          отступы — глубину надо посчитать на Python и отдать готовой.

        Запросов ровно два (категории + группировка товаров), независимо
        от числа категорий, то есть без N+1.

        Категории, до которых нельзя дойти от корня (например, битый
        родитель после ручной правки в базе), в дерево не попадают —
        заодно это защищает от бесконечной рекурсии при цикле.

        :return: плоский список узлов в порядке обхода «сверху вниз».
        """
        categories = list(self.order_by("name"))

        children: dict[int | None, list[Category]] = defaultdict(list)
        for category in categories:
            children[category.parent_id].append(category)

        # Один запрос: сколько активных товаров в каждой категории.
        rows = (
            Product.objects.filter(is_active=True)
            .values("category_id")
            .annotate(total=Count("pk"))
        )
        direct_counts = {row["category_id"]: row["total"] for row in rows}

        def build(parent_id: int | None, depth: int) -> tuple[list[CategoryNode], int]:
            """Собирает поддерево и возвращает (узлы, товаров во всём поддереве)."""
            nodes: list[CategoryNode] = []
            subtree_total = 0
            for category in children.get(parent_id, []):
                nested_nodes, nested_total = build(category.pk, depth + 1)
                counted = direct_counts.get(category.pk, 0) + nested_total
                nodes.append(
                    CategoryNode(
                        category=category,
                        depth=depth,
                        products_count=counted,
                    )
                )
                nodes.extend(nested_nodes)
                subtree_total += counted
            return nodes, subtree_total

        nodes, _ = build(None, 0)
        return nodes


class Category(models.Model):
    """Категория товаров. Поддерживает вложенность через ``parent``."""

    name = models.CharField("название", max_length=100)
    # Слаги только латинские: кириллица транслитерируется в unique_slugify.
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

    #: Заполняется аннотацией в ``CategoryQuerySet.with_products_count()``.
    #: Обычная аннотация (без значения) — это подсказка для mypy и IDE,
    #: а не поле модели: Django такие строки просто игнорирует.
    products_count: int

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
        query = urlencode({"category": self.slug})
        return f"{reverse('products:product-list')}?{query}"

    def descendant_ids(self) -> list[int]:
        """ID этой категории и всех вложенных в неё подкатегорий.

        Нужно для фильтра каталога: выбрав «Напитки», пользователь ожидает
        увидеть и товары из «Чай» и «Кофе», а не пустой список.

        :return: список ID, начиная с собственного.
        """
        ids = [self.pk]
        frontier = [self.pk]
        while frontier:
            frontier = list(
                Category.objects.filter(parent_id__in=frontier).values_list(
                    "pk", flat=True
                )
            )
            ids.extend(frontier)
        return ids

    def __str__(self) -> str:
        if self.parent_id:
            return f"{self.parent} / {self.name}"
        return self.name


@dataclass(frozen=True)
class CategoryNode:
    """Узел дерева категорий для интерфейса.

    Модель знает про ``parent``, но шаблону этого мало: чтобы нарисовать
    отступ, нужна глубина, а чтобы показать «Пиво (7)» — счётчик вместе
    с подкатегориями. Оба числа считает :meth:`CategoryQuerySet.as_tree`.
    """

    category: Category
    depth: int
    products_count: int

    @property
    def indent(self) -> str:
        """Префикс пункта списка: сдвиг по глубине и тире.

        Пробелы именно неразрывные (``\\u00a0``): обычные в начале текста
        HTML схлопывает, и отступа не будет. Внутри ``<option>`` так же
        работает — браузер показывает их как обычные пробелы.
        """
        if self.depth == 0:
            return ""
        return "\u00a0" * (INDENT_WIDTH * self.depth) + "— "


class ProductQuerySet(models.QuerySet["Product"]):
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

    def search(self, query: str | None) -> ProductQuerySet:
        """Ищет товары по названию и описанию.

        На PostgreSQL поиск регистронезависимый: Django компилирует
        ``icontains`` в ``UPPER(x) LIKE UPPER(%s)``. На SQLite учёт регистра
        работает только для латиницы — встроенная ``lower()`` не знает
        про кириллицу, поэтому локальные проверки с кириллицей в разном
        регистре будут давать ложные нули (ограничение движка, не кода).

        :param query: строка поиска; пустая или None — фильтр не применяется.
        :return: отфильтрованный queryset.
        """
        query = (query or "").strip()
        if not query:
            return self
        return self.filter(
            Q(name__icontains=query) | Q(description__icontains=query)
        )

    def in_price_range(
        self,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
    ) -> ProductQuerySet:
        """Ограничивает выборку диапазоном цен (границы включительно).

        Проверка идёт на ``is not None``, а не на истинность: цена 0 —
        валидная граница, и ``if min_price:`` молча отбросил бы её.

        :param min_price: нижняя граница; None — без ограничения.
        :param max_price: верхняя граница; None — без ограничения.
        :return: отфильтрованный queryset.
        """
        conditions = Q()
        if min_price is not None:
            conditions &= Q(price__gte=min_price)
        if max_price is not None:
            conditions &= Q(price__lte=max_price)
        return self.filter(conditions)

    def sort_by(self, key: str | None) -> ProductQuerySet:
        """Сортирует выборку по ключу из интерфейса каталога.

        Неизвестный ключ (или ``None``) — это сортировка по умолчанию,
        «сначала новые». Выборка обязана быть упорядоченной всегда:
        пагинация по неупорядоченному queryset'у показывает один товар
        дважды и теряет другой (DRF честно предупреждает об этом).

        Ключ ``popular`` работает только после ``.with_rating()``,
        иначе Django бросит FieldError: колонки ``reviews_count`` нет.

        :param key: "price_asc", "price_desc", "new" или "popular".
        :return: отсортированный queryset.
        """
        ordering = {
            "popular": "-reviews_count",
            "price_asc": "price",
            "price_desc": "-price",
        }.get(key or "", "-created_at")
        return self.order_by(ordering)


class Product(models.Model):
    """Товар каталога."""

    name = models.CharField("название", max_length=255)
    # Слаги только латинские: кириллица транслитерируется в unique_slugify.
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

    #: Заполняется аннотацией в ``ProductAdmin.get_queryset`` (Sum по позициям).
    #: None — товар ещё ни разу не покупали.
    sold_quantity: int | None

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
