"""Тесты каталога: фильтры, поиск, сортировка, пагинация, дерево категорий."""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from io import StringIO
from pathlib import Path
from typing import Any, Callable

import pytest
from django.conf import settings
from django.db import connection
from django.test import Client
from django.urls import reverse

from products.models import Category, Product

pytestmark = pytest.mark.django_db


def names(response: Any) -> list[str]:
    """Названия товаров из контекста страницы каталога."""
    return [product.name for product in response.context["products"]]


def test_list_shows_only_active_products(
    client: Client,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """Снятый с продажи товар в каталог не попадает."""
    make_product(name="Скрытый", is_active=False)

    response = client.get(reverse("products:product-list"))

    assert response.status_code == 200
    assert names(response) == ["Лагер"]


def test_root_category_filter_includes_subcategories(
    client: Client,
    product: Product,
    child_category: Any,
    make_product: Callable[..., Product],
) -> None:
    """Фильтр по «Пиву» показывает и товары из «Светлого».

    Ровно то, ради чего в модели есть ``descendant_ids()``.
    """
    make_product(name="Светлое №1", product_category=child_category)

    response = client.get(reverse("products:product-list"), {"category": "pivo"})

    assert sorted(names(response)) == ["Лагер", "Светлое №1"]


def test_unknown_category_gives_empty_list(
    client: Client,
    product: Product,
) -> None:
    """Опечатка в slug'е — пустой каталог, а не весь список товаров."""
    response = client.get(reverse("products:product-list"), {"category": "net-takoy"})

    assert response.status_code == 200
    assert names(response) == []


def test_search_matches_name_and_description(
    client: Client,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """Поиск ищет по названию и по описанию."""
    make_product(name="Стаут", description="Плотный кофейный вкус")

    # Регистр в запросе совпадает с данными: SQLite сворачивает регистр
    # только для латиницы (см. ProductQuerySet.search), поэтому проверка
    # «стаут» находит «Стаут» только на PostgreSQL — см. тест ниже.
    by_name = client.get(reverse("products:product-list"), {"q": "Стаут"})
    by_description = client.get(reverse("products:product-list"), {"q": "кофейный"})

    assert names(by_name) == ["Стаут"]
    assert names(by_description) == ["Стаут"]


@pytest.mark.skipif(
    connection.vendor == "sqlite",
    reason="SQLite не сворачивает регистр кириллицы: leчится переходом на PostgreSQL",
)
def test_search_is_case_insensitive_for_cyrillic(
    client: Client,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """Поиск в нижнем регистре находит товар в верхнем — на PostgreSQL."""
    make_product(name="Стаут")

    response = client.get(reverse("products:product-list"), {"q": "стаут"})

    assert names(response) == ["Стаут"]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"min_price": "300"}, ["Дорогой", "Средний"]),
        ({"max_price": "300"}, ["Лагер"]),
        ({"min_price": "300", "max_price": "500"}, ["Средний"]),
    ],
)
def test_price_range_filter(
    client: Client,
    product: Product,
    make_product: Callable[..., Product],
    params: dict[str, str],
    expected: list[str],
) -> None:
    """Границы цены можно задавать по отдельности и вместе."""
    make_product(name="Средний", price="400.00")
    make_product(name="Дорогой", price="900.00")

    response = client.get(reverse("products:product-list"), params)

    assert sorted(names(response)) == expected


def test_price_filter_ignores_garbage(
    client: Client,
    product: Product,
) -> None:
    """Мусор в min_price не ломает страницу: фильтр просто не применяется."""
    response = client.get(reverse("products:product-list"), {"min_price": "дорого"})

    assert response.status_code == 200
    assert names(response) == ["Лагер"]


def test_sorting_by_price(
    client: Client,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """Сортировка по цене работает в обе стороны."""
    make_product(name="Дешёвый", price="100.00")
    make_product(name="Дорогой", price="900.00")

    ascending = client.get(reverse("products:product-list"), {"sort": "price_asc"})
    descending = client.get(reverse("products:product-list"), {"sort": "price_desc"})

    assert names(ascending) == ["Дешёвый", "Лагер", "Дорогой"]
    assert names(descending) == ["Дорогой", "Лагер", "Дешёвый"]


def test_unknown_sort_falls_back_to_default(
    client: Client,
    product: Product,
) -> None:
    """Неизвестная сортировка не роняет страницу."""
    response = client.get(reverse("products:product-list"), {"sort": "podoroze"})

    assert response.status_code == 200
    assert response.context["selected_sort"] == "new"


def test_pagination_splits_thirteen_products(
    client: Client,
    product: Product,
    make_product: Callable[..., Product],
) -> None:
    """13 товаров при PAGE_SIZE=12 делятся на две страницы."""
    for index in range(12):
        make_product(name=f"Товар {index}")

    first = client.get(reverse("products:product-list"))
    second = client.get(reverse("products:product-list"), {"page": 2})

    assert first.context["paginator"].num_pages == 2
    assert len(first.context["products"]) == 12
    assert len(second.context["products"]) == 1


def test_category_tree_counts_include_subcategories(
    client: Client,
    product: Product,
    child_category: Any,
    make_product: Callable[..., Product],
) -> None:
    """У «Пива» в фильтре 2 товара: свой и из подкатегории."""
    make_product(name="Светлое №1", product_category=child_category)

    response = client.get(reverse("products:product-list"))

    counts = {node.category.slug: node.products_count for node in response.context["categories"]}
    assert counts["pivo"] == 2
    assert counts["svetloe"] == 1


def test_detail_page_shows_product_and_reviews(
    client: Client,
    product: Product,
) -> None:
    """Страница товара открывается по слагу и показывает название."""
    response = client.get(product.get_absolute_url())

    assert response.status_code == 200
    assert response.context["product"] == product
    assert "Лагер" in response.content.decode()


def test_inactive_product_detail_returns_404(
    client: Client,
    make_product: Callable[..., Product],
) -> None:
    """Снятый товар недоступен и по прямой ссылке."""
    hidden = make_product(name="Скрытый", is_active=False)

    response = client.get(reverse("products:product-detail", args=[hidden.slug]))

    assert response.status_code == 404


def test_products_page_available_at_both_urls(
    client: Client,
    product: Product,
) -> None:
    """По ТЗ каталог живёт и на ``/``, и на ``/products/``."""
    assert client.get("/").status_code == 200
    assert client.get("/products/").status_code == 200


def test_seed_force_does_not_duplicate_gallery_rows(
    tmp_path: Any,
    settings: Any,
    make_category: Callable[..., Any],
) -> None:
    """Повторная перерисовка картинок (--force) заменяет фото, а не копирует.

    Раньше --force добавлял ещё один комплект снимков галереи: файлы ложились
    рядом со старыми с суффиксом, и у товара оказывалось вдвое больше фото.
    Тест дёргает внутренний метод намеренно: гонять весь каталог (десятки
    картинок) ради этой проверки слишком долго.
    """
    from products.management.commands.seed_catalog import CATALOG, Command

    settings.MEDIA_ROOT = tmp_path
    data = CATALOG[0]["children"][0]["products"][0]
    product = Product.objects.create(
        name=data["name"],
        category=make_category("Проверка"),
        price=data["price"],
        stock=1,
        description="Временный товар для теста.",
    )
    command = Command()

    command._attach_images(product, data, replace=True)
    first_pass = product.images.count()

    command._attach_images(product, data, replace=True)

    assert first_pass > 0
    assert product.images.count() == first_pass
    for image in product.images.all():
        name = image.image.name
        assert name is not None
        assert image.image.storage.exists(name)


def test_seed_catalog_is_idempotent(tmp_path: Any, settings: Any) -> None:
    """Повторный запуск наполнения не плодит категории и товары.

    Команда вызывается с ``--no-images``: картинки рисуются секундами,
    а проверить нужно другое — что ``get_or_create`` действительно не
    создаёт дубликаты при каждом деплое.
    """
    from django.core.management import call_command

    from products.management.commands.seed_catalog import CATALOG

    settings.MEDIA_ROOT = tmp_path
    expected_products = sum(
        len(group["products"]) for block in CATALOG for group in block["children"]
    )

    # stdout=StringIO(): вывод команды не должен засорять отчёт pytest.
    quiet = StringIO()
    call_command("seed_catalog", "--no-images", stdout=quiet)
    first_pass = (Category.objects.count(), Product.objects.count())
    call_command("seed_catalog", "--no-images", stdout=quiet)

    assert (Category.objects.count(), Product.objects.count()) == first_pass
    assert Product.objects.count() == expected_products


# ---------------------------------------------------------------------------
# Шапка и иконка сайта
# ---------------------------------------------------------------------------
def test_favicon_request_redirects_to_a_real_file(client: Client) -> None:
    """`/favicon.ico` не отдаёт 404: браузер просит его мимо разметки."""
    from django.templatetags.static import static

    response = client.get("/favicon.ico")

    assert response.status_code == 301
    assert response["Location"] == static("img/favicon.ico")


def test_catalog_page_declares_icons_and_logo_mark(client: Client) -> None:
    """В шапке страницы есть иконки всех трёх форматов и значок логотипа."""
    html = client.get(reverse("products:product-list")).content.decode()

    assert "img/favicon.svg" in html
    assert "img/favicon-32.png" in html
    assert "img/apple-touch-icon.png" in html
    assert 'class="logo__mark"' in html
    # Шаблонные комментарии не должны утекать в HTML: {# #} в Django
    # работает только в одну строку, и многострочный молча печатается.
    assert "{#" not in html
    assert "{%" not in html


def test_static_svg_files_are_valid_xml() -> None:
    """Каждый SVG в static/ — валидный XML.

    Браузеры многое прощают в HTML, но SVG внутри ``<img>`` разбирают как
    строгий XML: один двойной дефис внутри комментария — и картинка молча
    не показывается, хотя файл отдаётся с кодом 200. Ровно так и пропал
    значок в шапке, пока комментарий в иконке содержал имена CSS-переменных.
    """
    svg_files = sorted((Path(settings.BASE_DIR) / "static").rglob("*.svg"))

    assert svg_files, "в static/ не нашлось ни одного svg"
    for path in svg_files:
        ElementTree.parse(path)  # ParseError означает битый файл


def test_icon_files_declared_in_the_page_exist() -> None:
    """Каждая иконка из разметки действительно лежит в static/img."""
    img_dir = Path(settings.BASE_DIR) / "static" / "img"

    for name in ("favicon.svg", "favicon-32.png", "apple-touch-icon.png"):
        assert (img_dir / name).is_file(), f"нет файла {name}"
