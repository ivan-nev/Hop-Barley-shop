"""Представления каталога товаров."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import QuerySet
from django.views.generic import DetailView, ListView

from products.models import Category, Product
from reviews import services as reviews_services
from reviews.forms import ReviewForm

#: Варианты сортировки: ключ из GET-параметра и подпись в интерфейсе.
SORT_CHOICES: tuple[tuple[str, str], ...] = (
    ("new", "Сначала новые"),
    ("price_asc", "Сначала дешёвые"),
    ("price_desc", "Сначала дорогие"),
    ("popular", "Популярные"),
)

DEFAULT_SORT = "new"

#: Сколько товаров показывать на одной странице.
PAGE_SIZE = 12

#: Сколько отзывов показывать на странице товара.
DETAIL_REVIEWS_LIMIT = 20


def parse_decimal(value: str | None) -> Decimal | None:
    """Превращает значение GET-параметра в неотрицательный ``Decimal``.

    Пользователь может прислать что угодно, поэтому мусор молча
    игнорируется: некорректная цена просто не применяется как фильтр.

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


class ProductListView(ListView):
    """Каталог: поиск, фильтры по категории и цене, сортировка, пагинация."""

    model = Product
    template_name = "products/product_list.html"
    context_object_name = "products"
    paginate_by = PAGE_SIZE

    def get_sort_key(self) -> str:
        """Возвращает корректный ключ сортировки, подставляя значение по умолчанию."""
        sort = self.request.GET.get("sort") or DEFAULT_SORT
        if sort not in {key for key, _ in SORT_CHOICES}:
            return DEFAULT_SORT
        return sort

    def get_selected_category(self) -> Category | None:
        """Находит категорию из GET-параметра или возвращает ``None``."""
        slug = self.request.GET.get("category")
        if not slug:
            return None
        return Category.objects.filter(slug=slug).first()

    def get_queryset(self) -> QuerySet[Product]:
        """Собирает выборку из методов ``ProductQuerySet``."""
        params = self.request.GET
        queryset = (
            Product.objects.active()
            .with_category()
            .with_rating()
            .search(params.get("q"))
            .in_price_range(
                parse_decimal(params.get("min_price")),
                parse_decimal(params.get("max_price")),
            )
            .sort_by(self.get_sort_key())
        )

        category = self.get_selected_category()
        if category is not None:
            queryset = queryset.filter(category__in=category.descendant_ids())

        return queryset

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Добавляет в контекст параметры фильтров для формы и пагинации."""
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)

        category = self.get_selected_category()

        context.update(
            {
                # Дерево, а не плоский список: у пункта есть глубина
                # (для отступа) и счётчик вместе с подкатегориями.
                "categories": Category.objects.as_tree(),
                "sort_choices": SORT_CHOICES,
                "selected_sort": self.get_sort_key(),
                "selected_category": category,
                "query": self.request.GET.get("q", ""),
                "min_price": self.request.GET.get("min_price", ""),
                "max_price": self.request.GET.get("max_price", ""),
                # Готовый querystring без page — для ссылок пагинации.
                "querystring": params.urlencode(),
                "has_filters": bool(params),
            }
        )
        return context


class ProductDetailView(DetailView):
    """Страница товара: галерея, характеристики, отзывы и форма отзыва."""

    model = Product
    template_name = "products/product_detail.html"
    context_object_name = "product"
    slug_field = "slug"
    slug_url_kwarg = "slug"

    def get_queryset(self) -> QuerySet[Product]:
        """Только активные товары, с категорией и рейтингом."""
        return (
            Product.objects.active()
            .with_category()
            .with_rating()
            .prefetch_related("images")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Добавляет отзывы и форму отзыва.

        Форма показывается только тому, кто купил товар и ещё не оставил
        отзыв: иначе пользователь натыкался бы на отказ уже после отправки.

        :return: контекст шаблона.
        """
        context = super().get_context_data(**kwargs)
        context["reviews"] = (
            self.object.reviews.filter(is_published=True)
            .select_related("user")
            .order_by("-created_at")[:DETAIL_REVIEWS_LIMIT]
        )

        user = self.request.user
        user_review = None
        if user.is_authenticated:
            user_review = self.object.reviews.filter(user=user).first()

        form_allowed = (
            user.is_authenticated
            and user_review is None
            and reviews_services.can_review(user, self.object)
        )
        context.update(
            {
                "user_review": user_review,
                "can_review": form_allowed,
                "review_form": (
                    ReviewForm(user=user, product=self.object)
                    if form_allowed
                    else None
                ),
            }
        )
        return context
