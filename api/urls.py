"""Маршруты REST API.

Итоговая карта адресов:

==========================================  =======================  ===========
URL                                          Вьюха                    Авторизация
==========================================  =======================  ===========
``/api/products/``                           ``ProductViewSet``       нет
``/api/products/<id>/``                      ``ProductViewSet``       нет
``/api/products/<id>/reviews/``              ``ReviewListCreateView`` GET — нет,
                                                                      POST — JWT
``/api/cart/``                               ``CartView``             не нужна
``/api/orders/``                             ``OrderViewSet``         JWT
``/api/orders/<id>/``                        ``OrderViewSet``         JWT
``/api/users/register/``                     ``RegisterView``         нет
``/api/users/login/``                        ``TokenObtainPairView``  нет
``/api/users/token/refresh/``                ``TokenRefreshView``     нет
``/api/schema/``                             ``SpectacularAPIView``   нет
``/api/docs/``                               Swagger UI               нет
==========================================  =======================  ===========

Роутер (``DefaultRouter``) сам создаёт URL'ы из ``ViewSet``:
``products/``, ``products/<pk>/`` и корень ``/api/`` со списком ресурсов.
Руками писать ``path()`` для каждого действия не нужно — это и есть
смысл ViewSet'ов.

Документация:

* ``/api/schema/`` — OpenAPI 3 в YAML, ``/api/docs/`` — Swagger UI;
* тела корзины и ответы заказов описаны через ``@extend_schema``
  в ``api/views.py`` (иначе генератор их не угадает);
* проверить схему перед коммитом:

  ``python manage.py spectacular --validate --fail-on-warn``

* в Swagger нажать Authorize и вставить ``Bearer <access>`` из
  ``/api/users/login/``.
"""

from __future__ import annotations

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from api.views import (
    CartView,
    OrderViewSet,
    ProductViewSet,
    RegisterView,
    ReviewListCreateView,
)

router = DefaultRouter()
router.register("products", ProductViewSet, basename="product")
router.register("orders", OrderViewSet, basename="order")

urlpatterns = [
    # Отзывы объявляем до роутера: маршрут вложенный, и так он читается
    # сверху вниз в том же порядке, в каком живёт в схеме.
    path(
        "products/<int:product_id>/reviews/",
        ReviewListCreateView.as_view(),
        name="product-reviews",
    ),
    path("", include(router.urls)),
    path("cart/", CartView.as_view(), name="cart"),
    path("users/register/", RegisterView.as_view(), name="user-register"),
    # Готовые вьюхи simplejwt: логин отдаёт access+refresh, refresh — новую пару.
    path("users/login/", TokenObtainPairView.as_view(), name="user-login"),
    path("users/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]
