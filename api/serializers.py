"""Сериализаторы REST API.

Сериализатор — переводчик между Python-объектами и JSON:

* ``obj -> dict`` — отдать клиенту (``serializer.data``);
* ``dict -> obj`` — принять от клиента и сохранить (``serializer.save()``).

``ModelSerializer`` выводит поля из модели по ``Meta.model`` и ``Meta.fields``,
``Serializer`` — это просто набор полей без модели: удобен для входных
данных, которые не совпадают один-к-одному с таблицей.

TODO в этом файле: 34, 35, 37, 39.
"""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from orders.models import Order, OrderItem
from products.models import Category, Product, ProductImage
from reviews.models import Review
from users.models import User


class CategorySerializer(serializers.ModelSerializer):
    """Образец: модель без вложенности, поля выводятся автоматически.

    ``fields`` обязателен: DRF намеренно не умеет «отдать все поля модели»,
    чтобы наружу случайно не утекло лишнее (служебные флаги, связи).
    """

    class Meta:
        model = Category
        fields = ("id", "name", "slug")


class ProductImageSerializer(serializers.ModelSerializer):
    """Кадр галереи.

    ``image`` — это ``ImageField`` модели, DRF сам превратит его в URL.
    Правда, в относительном виде (``/media/...``): собрать абсолютный URL
    должен вызывающий код — см. TODO 34.
    """

    class Meta:
        model = ProductImage
        fields = ("id", "image", "alt", "position")


class ProductListSerializer(serializers.ModelSerializer):
    """Карточка товара в списке.

    ``rating_avg`` и ``reviews_count`` — не поля модели, а аннотации из
    ``ProductQuerySet.with_rating()``. Если во вьюхе забыть вызвать
    ``with_rating()``, DRF упадёт с AttributeError — это будет подсказкой.
    """

    category = CategorySerializer(read_only=True)
    image = serializers.SerializerMethodField()
    rating_avg = serializers.FloatField(read_only=True)
    reviews_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Product
        fields = (
            "id",
            "name",
            "slug",
            "price",
            "stock",
            "is_active",
            "image",
            "category",
            "rating_avg",
            "reviews_count",
        )

    def get_image(self, obj: Product) -> str | None:
        """Возвращает абсолютный URL главной картинки.

        TODO 34 (часть 1). Подсказки:

        * у товара картинка необязательна — верните ``None``, если её нет;
        * ``obj.image.url`` даёт путь вида ``/media/products/x.jpg``.
          Клиент на другом домене по такому пути ничего не найдёт,
          поэтому нужен ``request.build_absolute_uri(obj.image.url)``;
        * ``request`` доступен как ``self.context["request"]``.
        """
        raise NotImplementedError("TODO 34: ProductListSerializer.get_image")


class ProductDetailSerializer(ProductListSerializer):
    """Страница товара: то же, что в списке, плюс описание и галерея."""

    images = serializers.SerializerMethodField()

    class Meta(ProductListSerializer.Meta):
        fields = ProductListSerializer.Meta.fields + ("description", "images")

    def get_images(self, obj: Product) -> list[dict[str, Any]]:
        """Отдаёт галерею товара.

        TODO 34 (часть 2). Подсказки:

        * ``obj.images.all()`` — обратная связь ``related_name="images"``;
          во вьюхе должно стоять ``prefetch_related("images")``, иначе
          получится запрос на каждый товар (N+1);
        * у каждой картинки нужен абсолютный URL — сделайте маленький
          помощник и переиспользуйте его в ``get_image``, чтобы не
          дублировать ``build_absolute_uri`` дважды;
        * ``ProductImageSerializer(image, context=self.context).data``
          отдаст готовый словарь — так не придётся собирать его руками.
        """
        raise NotImplementedError("TODO 34: ProductDetailSerializer.get_images")


class RegisterSerializer(serializers.ModelSerializer):
    """Регистрация: ``POST /api/users/register/``.

    Пароль в модели хранится хешем, поэтому обычный ``ModelSerializer``
    его не сохранит правильно: нужен ``write_only`` + ``create_user``.
    """

    password = serializers.CharField(write_only=True, min_length=8)
    password2 = serializers.CharField(write_only=True, label="повтор пароля")

    class Meta:
        model = User
        fields = (
            "username",
            "email",
            "first_name",
            "last_name",
            "phone",
            "password",
            "password2",
        )

    def validate_email(self, value: str) -> str:
        """Проверяет, что email ещё не занят.

        TODO 35 (часть 1). Подсказки:

        * сравнивать надо без учёта регистра: ``filter(email__iexact=value)``;
        * email в базе храните в нижнем регистре (``value.lower()``),
          иначе ``Ivan@mail.ru`` и ``ivan@mail.ru`` станут разными людьми;
        * занятый email — это ``serializers.ValidationError("...")``,
          то есть ответ 400, а не 500.
        """
        raise NotImplementedError("TODO 35: RegisterSerializer.validate_email")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Сверяет пароль и повтор.

        TODO 35 (часть 2). Подсказки:

        * ``attrs["password"] != attrs["password2"]`` — ошибка;
        * ``password2`` в ``attrs`` оставаться не должен: поля модели с таким
          именем нет, ``create_user(**attrs)`` на нём упадёт;
        * ``django.contrib.auth.password_validation.validate_password``
          прогонит пароль по валидаторам из настроек — хороший бонус.
        """
        raise NotImplementedError("TODO 35: RegisterSerializer.validate")

    def create(self, validated_data: dict[str, Any]) -> User:
        """Создаёт пользователя с захешированным паролем.

        TODO 35 (часть 3). Подсказки:

        * ``User.objects.create_user(**validated_data)`` — метод менеджера,
          он сам хеширует пароль через ``set_password``;
        * ``User.objects.create(...)`` пароль запишет открытым текстом —
          так делать нельзя.
        """
        raise NotImplementedError("TODO 35: RegisterSerializer.create")


class ReviewSerializer(serializers.ModelSerializer):
    """Отзыв. Автор берётся из запроса, а не из тела — иначе кто угодно
    мог бы писать отзывы от чужого имени."""

    author = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Review
        fields = ("id", "author", "rating", "comment", "created_at")
        read_only_fields = ("id", "created_at")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Проверяет право на отзыв.

        TODO 37 (часть 1). Подсказки:

        * правило уже описано в ``reviews.services.can_review(user, product)``
          — переиспользуйте его, а не копируйте запрос;
        * товар лежит в ``self.context["product"]`` (его положит вьюха);
        * нельзя оставить второй отзыв на тот же товар — уникальность
          ``(product, user)`` есть в модели, проверьте заранее и верните
          понятную ошибку, иначе клиент получит 500 на IntegrityError;
        * ошибка — ``serializers.ValidationError("текст")``.
        """
        raise NotImplementedError("TODO 37: ReviewSerializer.validate")

    def create(self, validated_data: dict[str, Any]) -> Review:
        """Создаёт отзыв, подставляя товар и автора.

        TODO 37 (часть 2). Подсказки:

        * ни ``product``, ни ``user`` в теле запроса нет — берите из
          ``self.context`` и ``self.context["request"].user``;
        * ``Review.objects.create(...)`` сам вызовет ``full_clean``?
          Нет — ``save()`` не валидирует. Поэтому правило из ``clean()``
          надо продублировать проверкой в ``validate`` (см. выше).
        """
        raise NotImplementedError("TODO 37: ReviewSerializer.create")


class OrderItemSerializer(serializers.ModelSerializer):
    """Позиция заказа. ``subtotal`` — свойство модели, не колонка в базе,
    поэтому объявляем его явно."""

    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = ("product_name", "price", "quantity", "subtotal")


class OrderSerializer(serializers.ModelSerializer):
    """Заказ для чтения: всё, что нужно показать клиенту."""

    items = OrderItemSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "status",
            "status_display",
            "total_price",
            "payment_method",
            "contact_name",
            "contact_phone",
            "contact_email",
            "shipping_address",
            "comment",
            "created_at",
            "items",
        )
        # Статус, сумму и дату меняет сервер: клиент не должен присылать
        # «я оплатил» или «итого 1 рубль» — иначе это дыра в бизнес-логике.
        read_only_fields = ("id", "status", "total_price", "created_at", "items")


class OrderCreateSerializer(serializers.Serializer):
    """Входные данные оформления заказа.

    Корзины здесь нет намеренно: корзина живёт в сессии (``request.session``),
    поэтому клиент не может «нарисовать» состав заказа в теле запроса.

    Обратите внимание: это ``Serializer``, а не ``ModelSerializer`` — модель
    ``Order`` создаётся не здесь, а в ``orders.services.create_order_from_cart``,
    где есть блокировки и списание остатков.
    """

    contact_name = serializers.CharField(max_length=150)
    contact_phone = serializers.CharField(max_length=20)
    contact_email = serializers.EmailField()
    shipping_address = serializers.CharField()
    comment = serializers.CharField(required=False, allow_blank=True, default="")
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)

    def validate_contact_phone(self, value: str) -> str:
        """Проверяет телефон.

        TODO 39 (часть 1). Подсказки:

        * в ``orders/forms.py`` уже есть такое правило:
          ``len(re.sub(r"\\D", "", value)) < 10``;
        * копировать его сюда — плохо: правила разъедутся. Вынесите
          проверку в функцию (например, ``orders/validators.py``) и
          импортируйте в форму и сериализатор.
        """
        raise NotImplementedError("TODO 39: OrderCreateSerializer.validate_contact_phone")


class CartLineSerializer(serializers.Serializer):
    """Позиция корзины в ответе API (только чтение, модель не нужна).

    Это простой DTO: сериализатор описывает форму JSON-ответа.
    """

    product_id = serializers.IntegerField()
    name = serializers.CharField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    quantity = serializers.IntegerField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    stock = serializers.IntegerField()


class CartSerializer(serializers.Serializer):
    """Корзина целиком: позиции, итог и количество единиц."""

    items = CartLineSerializer(many=True)
    total_price = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_quantity = serializers.IntegerField()
