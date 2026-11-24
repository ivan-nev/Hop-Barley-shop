"""URL-маршруты каталога. Подключается в ``shop/urls.py`` под ``/``."""

from __future__ import annotations

from django.urls import path

from products import views

app_name = "products"

urlpatterns = [
    path("", views.ProductListView.as_view(), name="product-list"),
    # Конвертер <slug:> в Django понимает только латиницу, а слаги у нас
    # кириллические (slugify с allow_unicode), поэтому здесь <str:>.
    path(
        "product/<str:slug>/",
        views.ProductDetailView.as_view(),
        name="product-detail",
    ),
]
