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

TODO 40 (документация). Когда эндпоинты заработают:

1. ``python manage.py spectacular --file schema.yml --validate`` —
   проверить, что схема собирается без предупреждений;
2. добавить ``@extend_schema`` / ``@extend_schema_view`` в ``api/views.py``
   там, где схема угадывает неправильно: у ``CartView`` (тело запроса
   описано только словами в докстроке) и у ``OrderViewSet.create``
   (вход — ``OrderCreateSerializer``, выход — ``OrderSerializer``);
3. открыть ``/api/docs/`` и пройти по эндпоинтам через кнопку Authorize:
   ``Bearer <access token>`` из ``/api/users/login/``.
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
