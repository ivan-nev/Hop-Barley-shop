"""Вьюхи REST API.

Правила, по которым всё устроено:

* вьюха отвечает только за HTTP (принять запрос, отдать JSON);
  вся бизнес-логика лежит в сервисах (``orders.services``,
  ``reviews.services``) и переиспользуется из шаблонных вьюх;
* права объявляются явно в каждой вьюхе: ``AllowAny`` для публичного
  каталога, ``IsAuthenticated`` для заказов;
* «свои данные» фильтруются в ``get_queryset``, а не проверкой в теле
  метода: тогда чужой объект просто не находится и DRF вернёт 404;
* вход и выход описываются разными сериализаторами там, где они разные:
  ``OrderCreateSerializer`` на вход, ``OrderSerializer`` на выход.

Схема OpenAPI собирается из объявлений у вьюх; там, где DRF не может
угадать сам (тела корзины, ответ создания заказа), стоит ``@extend_schema``.
Проверка: ``python manage.py spectacular --validate --fail-on-warn``.
"""

from __future__ import annotations

from typing import Any, cast

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, permissions, status, viewsets
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import (
    CartAddSerializer,
    CartSerializer,
    CartUpdateSerializer,
    OrderCancelSerializer,
    OrderCreateSerializer,
    OrderSerializer,
    ProductDetailSerializer,
    ProductListSerializer,
    RegisterSerializer,
    ReviewSerializer,
)
from orders.cart import Cart
from orders.models import Order
from orders.services import CheckoutError, create_order_from_cart
from products.models import Category, Product
from products.utils import parse_decimal
from reviews.models import Review
from users.models import User

#: Фильтры каталога: то же, что понимает шаблонная страница ``/products/``.
CATALOG_FILTERS = [
    OpenApiParameter(
        "category",
        str,
        description="Slug категории; товары подкатегорий тоже попадут в выборку",
    ),
    OpenApiParameter("q", str, description="Поиск по названию и описанию"),
    OpenApiParameter("min_price", float, description="Нижняя граница цены"),
    OpenApiParameter("max_price", float, description="Верхняя граница цены"),
    OpenApiParameter(
        "sort",
        str,
        enum=["new", "price_asc", "price_desc", "popular"],
        description="Сортировка; неизвестное значение игнорируется",
    ),
]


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

    @extend_schema(parameters=CATALOG_FILTERS)
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Список товаров с фильтрами из query-параметров (см. ``CATALOG_FILTERS``)."""
        return super().list(request, *args, **kwargs)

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
        """Возвращает товар из URL (только активный — как и в каталоге).

        ``get_object_or_404`` даёт 404 на несуществующий id — это
        правильнее, чем пустой список отзывов на «товар, которого нет».
        Результат кэшируется: за один запрос метод вызывают дважды
        (queryset и контекст сериализатора), а лишний запрос ни к чему.
        """
        if not hasattr(self, "_product"):
            self._product = get_object_or_404(
                Product.objects.active(),
                pk=self.kwargs["product_id"],
            )
        return self._product

    def get_queryset(self) -> QuerySet[Review]:
        """Опубликованные отзывы этого товара, свежие сверху.

        ``is_published=False`` — отзыв, скрытый модератором в админке:
        в API он попадать не должен, иначе модерация бессмысленна.
        ``select_related("user")`` убирает отдельный запрос на автора
        каждого отзыва (в сериализаторе есть поле ``author``).
        """
        return (
            self.get_product()
            .reviews.filter(is_published=True)
            .select_related("user")
        )

    def get_serializer_context(self) -> dict[str, Any]:
        """Кладёт товар в контекст, чтобы сериализатор его увидел."""
        # dict(...): стабы DRF объявляют результат как Mapping,
        # а нам нужен изменяемый словарь.
        context = dict(super().get_serializer_context())
        context["product"] = self.get_product()
        return context


class RegisterView(generics.CreateAPIView):
    """Регистрация: ``POST /api/users/register/`` (без авторизации).

    Возможное улучшение (не обязательное по ТЗ): сразу возвращать пару
    токенов, чтобы клиенту не пришлось делать второй запрос на логин.
    Понадобится ``rest_framework_simplejwt.tokens.RefreshToken``
    и переопределённый ``create()``.
    """

    permission_classes = (permissions.AllowAny,)
    serializer_class = RegisterSerializer


@extend_schema_view(
    get=extend_schema(summary="Текущая корзина", responses={200: CartSerializer}),
    post=extend_schema(
        summary="Добавить товар",
        request=CartAddSerializer,
        responses={201: CartSerializer},
    ),
    patch=extend_schema(
        summary="Изменить количество",
        request=CartUpdateSerializer,
        responses={200: CartSerializer},
    ),
    delete=extend_schema(
        summary="Удалить позицию или очистить корзину",
        parameters=[
            OpenApiParameter(
                "product_id",
                int,
                required=False,
                description="Без параметра корзина очищается целиком",
            ),
        ],
        responses={200: CartSerializer},
    ),
)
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

    # ------------------------------------------------------------------
    # Общее для всех методов
    # ------------------------------------------------------------------

    def _cart(self) -> Cart:
        """Корзина текущего запроса (создаётся один раз на запрос)."""
        if not hasattr(self, "_cart_instance"):
            self._cart_instance = Cart(self.request)
        return self._cart_instance

    def _payload(self, cart: Cart) -> dict[str, Any]:
        """Корзина в той форме, которую описывает ``CartSerializer``.

        Ключи словаря — не «как удобно», а ровно имена полей сериализатора:
        ``CartSerializer`` читает их по именам и лишнего не прощает.
        """
        return {
            "items": [
                {
                    "product_id": line["product"].pk,
                    "name": line["product"].name,
                    "price": line["product"].price,
                    "quantity": line["quantity"],
                    "total": line["total_price"],
                    "stock": line["product"].stock,
                }
                for line in cart
            ],
            "total_price": cart.get_total_price(),
            "total_quantity": len(cart),
        }

    def _response(
        self,
        cart: Cart,
        *,
        status_code: int = status.HTTP_200_OK,
    ) -> Response:
        """Отдаёт корзину целиком: клиенту не нужен второй запрос за итогом."""
        return Response(CartSerializer(self._payload(cart)).data, status=status_code)

    def _validated_data(self, serializer_class: type[Any]) -> dict[str, Any]:
        """Разбирает тело запроса входным сериализатором (ошибки — 400)."""
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    @staticmethod
    def _active_product(product_id: int) -> Product:
        """Товар, который можно положить в корзину: только активный."""
        return get_object_or_404(Product.objects.active(), pk=product_id)

    # ------------------------------------------------------------------
    # HTTP-методы
    # ------------------------------------------------------------------

    def get(self, request: Request) -> Response:  # noqa: A003 — имя задано DRF
        """Отдаёт текущую корзину.

        Пустая корзина — это не 404, а 200 с пустым ``items``: для клиента
        «корзины нет» и «корзина пуста» — одно и то же состояние.
        """
        return self._response(self._cart())

    def post(self, request: Request) -> Response:
        """Добавляет товар в корзину: 201 и корзина целиком.

        ``Cart.add()`` сам обрежет количество по остатку, поэтому отдельная
        проверка склада здесь не нужна. Отдельно отбивается только товар,
        которого нет вовсе: иначе ``add()`` молча ничего не сделает,
        а клиент получит 201 и решит, что товар в корзине.
        """
        data = self._validated_data(CartAddSerializer)
        product = self._active_product(data["product_id"])
        if product.stock <= 0:
            raise ValidationError({"product_id": "Товара нет в наличии"})

        cart = self._cart()
        cart.add(product, quantity=data["quantity"])
        return self._response(cart, status_code=status.HTTP_201_CREATED)

    def patch(self, request: Request) -> Response:
        """Меняет количество позиции (0 — удалить).

        ``Cart.update()`` не создаёт позицию с нуля, поэтому товар, которого
        в корзине нет, — это 404: молчаливое «ничего не произошло» клиента
        запутает.
        """
        data = self._validated_data(CartUpdateSerializer)
        product = self._active_product(data["product_id"])

        cart = self._cart()
        if str(product.pk) not in cart.cart:
            raise NotFound("Этого товара нет в корзине")

        cart.update(product, quantity=data["quantity"])
        return self._response(cart)

    def delete(self, request: Request) -> Response:
        """Удаляет позицию или очищает корзину.

        ``product_id`` берём из query string, а не из тела: тело DELETE
        доходит до сервера далеко не всегда (прокси и клиенты его
        отбрасывают).
        """
        raw_id = request.query_params.get("product_id")
        cart = self._cart()

        if not raw_id:
            cart.clear()
            return self._response(cart)

        try:
            product_id = int(raw_id)
        except (TypeError, ValueError):
            raise ValidationError(
                {"product_id": "Ожидается целое число"},
            ) from None

        if str(product_id) not in cart.cart:
            raise NotFound("Этого товара нет в корзине")

        product = Product.objects.filter(pk=product_id).first()
        if product is None:
            # Товар удалили из каталога, пока он лежал в корзине:
            # Cart.remove() хочет объект, поэтому чистим id напрямую.
            cart.cart.pop(str(product_id), None)
            cart.save()
        else:
            cart.remove(product)
        return self._response(cart)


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

    def get_queryset(self) -> QuerySet[Order]:
        """Только заказы текущего пользователя, свежие сверху.

        ``filter(user=...)`` обязателен: без него любой авторизованный
        клиент прочитал бы чужие адреса, телефоны и суммы.
        ``prefetch_related("items")`` убирает запрос на позиции каждого
        заказа в списке.
        """
        user = self.request.user
        if not user.is_authenticated:
            # Страховка для генератора схемы и любых вызовов вне запроса.
            return Order.objects.none()
        return (
            Order.objects.filter(user=user)
            .prefetch_related("items")
            .order_by("-created_at")
        )

    @extend_schema(request=OrderCreateSerializer, responses={201: OrderSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Оформляет заказ из сессионной корзины.

        Состав заказа клиент не присылает: корзина живёт в сессии, иначе
        любой мог бы «нарисовать» себе заказ из чужих цен. Дальше работает
        ``create_order_from_cart`` — тот же сервис, что и у сайта, со
        блокировкой остатков, снапшотом цен и письмами после COMMIT.
        """
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        cart = Cart(request)
        try:
            order = create_order_from_cart(
                cart=cart,
                # IsAuthenticated уже проверил вход: здесь всегда User.
                user=cast(User, request.user),
                data=serializer.validated_data,
            )
        except CheckoutError as exc:
            # Пустая корзина, снятый с продажи товар, нехватка остатка:
            # это 400 с человеческим текстом, а не 500.
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # Корзина больше не нужна: товары переехали в заказ.
        cart.clear()
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={200: OrderSerializer})
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """``DELETE /api/orders/<id>/`` — отмена заказа."""
        order = self.get_object()
        return self._cancel(order)

    @extend_schema(request=OrderCancelSerializer, responses={200: OrderSerializer})
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """``PATCH /api/orders/<id>/`` — по ТЗ здесь тоже отмена.

        Разрешён только переход в ``cancelled``: сериализатор отклонит
        любое другое значение статуса с 400 — молча игнорировать чужие
        поля нельзя, клиент решит, что сохранил изменения.
        """
        serializer = OrderCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._cancel(self.get_object())

    def _cancel(self, order: Order) -> Response:
        """Переводит заказ в ``cancelled``, если модель это разрешает.

        Известное ограничение проекта: остатки на склад не возвращаются
        (так же ведёт себя массовое действие в админке).
        """
        if not order.can_be_cancelled:
            raise ValidationError(
                {
                    "status": (
                        f"Заказ в статусе «{order.get_status_display()}» "
                        "отменить нельзя"
                    ),
                },
            )

        order.status = Order.Status.CANCELLED
        order.save(update_fields=["status"])
        return Response(OrderSerializer(order).data)
