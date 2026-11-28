"""Корневая конфигурация URL проекта ``shop``."""

from __future__ import annotations

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from products.views import ProductListView

urlpatterns = [
    path("admin/", admin.site.urls),
    # Каталог по ТЗ доступен и на «/», и на «/products/».
    # Канонические адреса живут в namespace «products» (каталог на «/»,
    # товар на «/product/<slug>/»), а «/products/» отдаёт та же вьюха
    # без второго include — иначе Django ругается urls.W005 на дубль namespace.
    path("", include("products.urls")),
    path("products/", ProductListView.as_view(), name="product-list-alt"),
    path("", include("reviews.urls")),
    path("", include("orders.urls")),
    path("users/", include("users.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
