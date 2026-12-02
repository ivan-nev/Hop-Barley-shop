"""Корневая конфигурация URL проекта ``shop``."""

from __future__ import annotations

from django.conf import settings
from django.contrib import admin
from django.templatetags.static import static as static_url
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve

from orders.statistics import statistics_view
from products.views import ProductListView

urlpatterns = [
    # Дашборд аналитики ставим ДО "admin/": у админки есть catch-all,
    # который перехватывает всё под /admin/ и отдаёт 404, поэтому
    # маршрут после `path("admin/", admin.site.urls)` уже не сработает.
    path("admin/statistics/", statistics_view, name="admin-statistics"),
    path("admin/", admin.site.urls),
    # Часть клиентов и краулеров всё равно просит /favicon.ico, не читая
    # разметку. Отдаём редирект на реальный файл, чтобы в логах и в
    # отчёте Lighthouse не было 404.
    path(
        "favicon.ico",
        RedirectView.as_view(url=static_url("img/favicon.ico"), permanent=True),
    ),
    # Каталог по ТЗ доступен и на «/», и на «/products/».
    # Канонические адреса живут в namespace «products» (каталог на «/»,
    # товар на «/product/<slug>/»), а «/products/» отдаёт та же вьюха
    # без второго include — иначе Django ругается urls.W005 на дубль namespace.
    path("", include("products.urls")),
    path("products/", ProductListView.as_view(), name="product-list-alt"),
    path("", include("reviews.urls")),
    path("", include("orders.urls")),
    path("users/", include("users.urls")),
    # REST API живёт отдельным приложением: свои urls, сериализаторы и схема.
    path("api/", include("api.urls")),
]

if settings.SERVE_MEDIA:
    # Хелпер static() подключает маршрут только при DEBUG=True, а файлы
    # нужны и в бою (фото товаров). Поэтому маршрут описан руками.
    urlpatterns += [
        re_path(
            r"^media/(?P<path>.*)$",
            serve,
            {"document_root": settings.MEDIA_ROOT},
        ),
    ]
