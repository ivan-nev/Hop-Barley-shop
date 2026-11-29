"""Вьюхи REST API.

Правила, по которым всё устроено:

* вьюха отвечает только за HTTP (принять запрос, отдать JSON);
  вся бизнес-логика лежит в сервисах (``orders.services``,
  ``reviews.services``) и переиспользуется из шаблонных вьюх;
* права объявляются явно в каждой вьюхе: ``AllowAny`` для публичного
  каталога, ``IsAuthenticated`` для заказов;
* «свои данные» фильтруются в ``get_queryset``, а не проверкой в теле
  метода: тогда чужой объект просто не находится и DRF вернёт 404.

Осталось: 37 (список отзывов), 38 (корзина), 39 (заказы).
"""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, viewsets
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import (
    OrderCreateSerializer,
    OrderSerializer,
    ProductDetailSerializer,
    ProductListSerializer,
    RegisterSerializer,
    ReviewSerializer,
)
from orders.models import Order
from products.models import Category, Product
from products.utils import parse_decimal


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    """Каталог: ``GET /api/products/`` и ``GET /api/products/<id>/``.

    ``ReadOnlyModelViewSet`` — это список + деталь и никаких изменений:
    ровно то, что нужно публичному каталогу. Роутер сам развесит URL'ы
    (см. ``api/urls.py``), поэтому отдельных ``path()`` писать не нужно.
    """

    queryset = Product.objects.all()
    permission_classes = (permissions.AllowAny,)

    def get_serializer_class(self) -> type[Any]:
        """Разные сериализаторы на список и на деталь.

        В списке не нужны описание и галерея — это лишний вес в каждом
        из 12 элементов. Такой приём называют «thin list, fat detail».
        """
        if self.action == "retrieve":
            return ProductDetailSerializer
        return ProductListSerializer

    def get_queryset(self) -> QuerySet[Product]:
        """Собирает выборку каталога с фильтрами из query-параметров.

        Фильтры повторяют шаблонный каталог один в один, поэтому и хелперы
        общие: ``search()``, ``in_price_range()``, ``sort_by()`` из
        ``ProductQuerySet`` и ``parse_decimal`` из ``products.utils``.

        Поддерживаются ``category`` (slug), ``min_price``, ``max_price``,
        ``q`` и ``sort``.

        :return: queryset, готовый к пагинации.
        """
        params = self.request.query_params

        queryset = (
            Product.objects.active()
            .with_category()
            .with_rating()
            .search(params.get("q"))
            .in_price_range(
                parse_decimal(params.get("min_price")),
                parse_decimal(params.get("max_price")),
            )
            .sort_by(params.get("sort"))
        )

        # Галерея нужна только детальной странице: в списке из 12 карточек
        # это лишний запрос, который никто не увидит.
        if getattr(self, "action", None) == "retrieve":
            queryset = queryset.prefetch_related("images")

        slug = (params.get("category") or "").strip()
        if slug:
            category = Category.objects.filter(slug=slug).first()
            if category is None:
                # Неизвестная категория — пустая страница, а не весь каталог:
                # иначе опечатка в запросе молча отдавала бы все товары.
                return queryset.none()
            # Родительская категория отдаёт и товары подкатегорий.
            queryset = queryset.filter(category__in=category.descendant_ids())

        return queryset


class ReviewListCreateView(generics.ListCreateAPIView):
    """Отзывы товара: ``GET/POST /api/products/<product_id>/reviews/``.

    GET доступен всем (опубликованные отзывы), POST — только авторизованным.
    """

    serializer_class = ReviewSerializer

    def get_permissions(self) -> list[Any]:
        """POST требует авторизации, чтение — нет."""
        if self.request.method == "POST":
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    def get_product(self) -> Product:
        """Возвращает товар из URL.

        ``get_object_or_404`` даёт 404 на несуществующий id — это
        правильнее, чем пустой список отзывов на «товар, которого нет».
        """
        from django.shortcuts import get_object_or_404

        return get_object_or_404(Product, pk=self.kwargs["product_id"])

    def get_queryset(self) -> Any:
        """Отзывы конкретного товара.

        TODO 37 (часть 3). Подсказки:

        * только ``is_published=True`` — модерация в админке должна
          что-то значить;
        * ``select_related("user")``: в сериализаторе есть ``author``,
          без него будет запрос на каждый отзыв;
        * ``self.get_product()`` уже написан выше — используйте его.
        """
        raise NotImplementedError("TODO 37: ReviewListCreateView.get_queryset")

    def get_serializer_context(self) -> dict[str, Any]:
        """Кладёт товар в контекст, чтобы сериализатор его увидел."""
        context = super().get_serializer_context()
        context["product"] = self.get_product()
        return context


class RegisterView(generics.CreateAPIView):
    """Регистрация: ``POST /api/users/register/`` (без авторизации).

    TODO 35 (по желанию, после сериализатора): сразу возвращать пару
    токенов, чтобы клиенту не нужно было делать второй запрос на логин.
    Понадобится ``rest_framework_simplejwt.tokens.RefreshToken`` и
    переопределённый ``create()``.
    """

    permission_classes = (permissions.AllowAny,)
    serializer_class = RegisterSerializer


class CartView(APIView):
    """Корзина: ``GET/POST/PATCH/DELETE /api/cart/``.

    Живёт в ``request.session``, поэтому работает и для гостя, и для
    владельца JWT — без отдельной таблицы «корзина» в базе.

    Формат запросов:

    * ``POST``   ``{"product_id": 3, "quantity": 2}`` — добавить;
    * ``PATCH``  ``{"product_id": 3, "quantity": 0}`` — изменить
      (0 и меньше — позиция удаляется);
    * ``DELETE`` ``?product_id=3`` — удалить позицию, без параметра — очистить.

    Формат ответа (все методы возвращают корзину целиком):

    .. code-block:: json

        {
          "items": [
            {"product_id": 3, "name": "Лагер", "price": "249.00",
             "quantity": 2, "total": "498.00", "stock": 48}
          ],
          "total_price": "498.00",
          "total_quantity": 2
        }
    """

    permission_classes = (permissions.AllowAny,)

    def get(self, request: Request) -> Response:  # noqa: A003 — имя задано DRF
        """Отдаёт текущую корзину.

        TODO 38 (часть 1). Подсказки:

        * ``Cart(request)`` из ``orders.cart``;
        * ``for line in cart`` даёт словари ``product``/``quantity``/
          ``total_price`` — остальное (``product_id``, ``name``, ``price``,
          ``stock``) берётся из ``line["product"]``;
        * ``cart.get_total_price()`` — итог, ``len(cart)`` — число единиц
          товара (у ``Cart`` есть ``__len__``, но он считает именно штуки);
        * соберите словарь и отдайте через ``CartSerializer(...).data``:
          тогда форма ответа будет описана в схеме OpenAPI.
        """
        raise NotImplementedError("TODO 38: CartView.get")

    def post(self, request: Request) -> Response:
        """Добавляет товар в корзину.

        TODO 38 (часть 2). Подсказки:

        * ``product_id`` и ``quantity`` приходят в ``request.data``
          (это уже разобранный JSON или form-data);
        * товар ищите среди **активных**: ``Product.objects.active()``,
          иначе можно добавить в корзину снятый с продажи товар;
        * ``Product.objects.get`` бросает ``Product.DoesNotExist`` — это
          ваш 404, а не 500: ``get_object_or_404`` короче;
        * ``quantity`` может быть строкой или отсутствовать — приводите
          к int аккуратно (мусор → 400);
        * ``Cart.add()`` сам обрежет количество по остатку, поэтому
          отдельная проверка склада здесь не нужна;
        * ответ — 201 и корзина целиком (переиспользуйте ``get``).
        """
        raise NotImplementedError("TODO 38: CartView.post")

    def patch(self, request: Request) -> Response:
        """Меняет количество позиции (0 — удалить).

        TODO 38 (часть 3). Подсказки:

        * почти всё как в ``post``, только вызывается ``Cart.update()``;
        * убедитесь, что товар уже в корзине: ``update()`` не создаёт
          позицию с нуля, и молчаливое «ничего не произошло» клиента
          запутает — верните 404;
        * отрицательное количество — это не «минус два пива», это ошибка
          ввода: либо 400, либо трактуйте как удаление (как ``update``).
        """
        raise NotImplementedError("TODO 38: CartView.patch")

    def delete(self, request: Request) -> Response:
        """Удаляет позицию или очищает корзину.

        TODO 38 (часть 4). Подсказки:

        * ``request.query_params.get("product_id")`` — query string,
          а не тело: у DELETE тело редко доходит до сервера;
        * без параметра — ``Cart.clear()``;
        * проверьте, что позиция вообще была, иначе 404.
        """
        raise NotImplementedError("TODO 38: CartView.delete")


class OrderViewSet(viewsets.ModelViewSet):
    """Заказы текущего пользователя.

    * ``GET  /api/orders/`` — только свои заказы;
    * ``POST /api/orders/`` — оформить заказ из сессионной корзины;
    * ``GET  /api/orders/<id>/`` — свой заказ (чужой = 404);
    * ``PATCH/DELETE /api/orders/<id>/`` — отмена по правилам модели.
    """

    queryset = Order.objects.none()
    permission_classes = (permissions.IsAuthenticated,)
    # Без явного списка роутер разрешил бы ещё и PUT: полная замена заказа
    # через API — это не то, что нужно магазину.
    http_method_names = ("get", "post", "delete", "patch", "head", "options")

    def get_serializer_class(self) -> type[Any]:
        """На входе — данные формы, на выходе — заказ целиком."""
        if self.action == "create":
            return OrderCreateSerializer
        return OrderSerializer

    def get_queryset(self) -> Any:
        """Только заказы текущего пользователя.

        TODO 39 (часть 1). Подсказки:

        * фильтр ``user=self.request.user`` обязателен: без него любой
          авторизованный клиент прочитает чужие адреса и телефоны;
        * ``prefetch_related("items")`` — иначе на каждый заказ по запросу;
        * сортировка: свежие сверху (``-created_at``).
        """
        raise NotImplementedError("TODO 39: OrderViewSet.get_queryset")

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Оформляет заказ.

        TODO 39 (часть 2). Подсказки:

        * сериализатор: ``OrderCreateSerializer(data=request.data)``,
          ``is_valid(raise_exception=True)``;
        * дальше — ``orders.services.create_order_from_cart(cart=Cart(request),
          user=request.user, data=serializer.validated_data)``: это тот же
          код, что использует сайт, поэтому правила одни;
        * сервис бросает ``CheckoutError`` (пустая корзина, нет товара,
          не хватает остатка) — это 400 с человеческим текстом
          (``str(exc)``), а не 500;
        * после успеха корзину надо очистить: ``cart.clear()``;
        * ответ — 201 и ``OrderSerializer(order).data``
          (``self.get_serializer`` уже вернёт ``OrderCreateSerializer``,
          поэтому сериализатор ответа создавайте вручную).
        """
        raise NotImplementedError("TODO 39: OrderViewSet.create")

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """``DELETE /api/orders/<id>/`` — отмена заказа."""
        order = self.get_object()
        return self._cancel(order)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """``PATCH /api/orders/<id>/`` — по ТЗ здесь тоже отмена.

        Разрешаем только переход в ``cancelled``. Молча игнорировать
        остальные поля нельзя: клиент решит, что сохранил изменения.
        """
        order = self.get_object()
        requested = request.data.get("status")
        if requested not in (None, Order.Status.CANCELLED):
            return Response(
                {"status": ["Через API можно только отменить заказ."]},
                status=400,
            )
        return self._cancel(order)

    def _cancel(self, order: Order) -> Response:
        """Переводит заказ в ``cancelled``, если модель это разрешает.

        TODO 39 (часть 3). Подсказки:

        * правило уже есть: ``order.can_be_cancelled`` (только ``pending``
          и ``paid``); если нельзя — 400 с объяснением;
        * меняйте статус через ``order.save(update_fields=["status"])``;
        * известное ограничение проекта: остатки на склад не возвращаются
          (см. комментарий в ``orders/admin.py``) — так же и здесь;
        * верните 200 и ``OrderSerializer(order).data``.
        """
        raise NotImplementedError("TODO 39: OrderViewSet._cancel")
