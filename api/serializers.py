"""Сериализаторы REST API.

Сериализатор — переводчик между Python-объектами и JSON:

* ``obj -> dict`` — отдать клиенту (``serializer.data``);
* ``dict -> obj`` — принять от клиента и сохранить (``serializer.save()``).

``ModelSerializer`` выводит поля из модели по ``Meta.model`` и ``Meta.fields``,
``Serializer`` — это просто набор полей без модели: удобен для входных
данных, которые не совпадают один-к-одному с таблицей.

Готово: 34 (картинки), 35 (регистрация), 37 (отзывы).
Остался TODO 39 — общая проверка телефона для формы и API.
"""

from __future__ import annotations

from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from orders.models import Order, OrderItem
from orders.validators import validate_phone
from products.models import Category, Product, ProductImage
from reviews.models import Review
from reviews.services import can_review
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

    ``image`` — это ``ImageField`` модели. DRF отдаёт его как URL и, если
    в ``context`` есть ``request``, сразу делает адрес абсолютным: внутри
    ``FileField.to_representation`` вызывается ``build_absolute_uri``.
    Без ``request`` в контексте останется относительный ``/media/...``.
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
        # tuple[str, ...] вместо длинного кортежа: наследник
        # (ProductDetailSerializer) дописывает свои поля.
        fields: tuple[str, ...] = (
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

    def _absolute_url(self, url: str | None) -> str | None:
        """Достраивает домен: ``/media/x.jpg`` -> ``http://host/media/x.jpg``.

        Если сериализатор создали без ``request`` в контексте (например,
        в консоли), возвращаем путь как есть: падать из-за отсутствия
        запроса не должны.
        """
        if not url:
            return None
        request = self.context.get("request")
        if request is None:
            return url
        return request.build_absolute_uri(url)

    def get_image(self, obj: Product) -> str | None:
        """URL главной картинки товара или ``None``, если картинки нет.

        Поле объявлено как ``SerializerMethodField``, поэтому DRF не
        генерирует его сам: контракт «всегда абсолютный адрес» зафиксирован
        здесь явно, а не спрятан в настройках DRF.
        """
        if not obj.image:
            return None
        return self._absolute_url(obj.image.url)


class ProductDetailSerializer(ProductListSerializer):
    """Страница товара: то же, что в списке, плюс описание и галерея."""

    images = serializers.SerializerMethodField()

    class Meta(ProductListSerializer.Meta):
        fields = ProductListSerializer.Meta.fields + ("description", "images")

    def get_images(self, obj: Product) -> list[dict[str, Any]]:
        """Галерея товара — список словарей ``ProductImageSerializer``.

        ``many=True`` — штатный способ сериализовать набор объектов.
        ``context=self.context`` обязателен: без него вложенный сериализатор
        не увидит ``request`` и вернёт относительные ссылки. Домены
        достраивает сам DRF, поэтому второй раз звать ``_absolute_url``
        не нужно.

        ``obj.images.all()`` не делает запрос в цикле, если во вьюхе есть
        ``prefetch_related("images")``.
        """
        return list(
            ProductImageSerializer(
                obj.images.all(),
                many=True,
                context=self.context,
            ).data
        )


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
        """Приводит email к нижнему регистру и проверяет уникальность.

        ``__iexact`` — регистронезависимое сравнение на стороне базы:
        без него ``Ivan@mail.ru`` и ``ivan@mail.ru`` считались бы разными
        людьми. Занятый адрес — это ``ValidationError``, то есть ответ
        400, а не 500.
        """
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Этот email уже занят.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Сверяет пароль с повтором и убирает ``password2`` из данных.

        Поля ``password2`` в модели нет, поэтому в ``create_user(**attrs)``
        оно попасть не должно — иначе ``TypeError``.
        """
        password = attrs.get("password")
        # pop и вынимает, и удаляет — второй раз его вызывать не нужно:
        # ключа уже нет, и обычный pop("password2") бросит KeyError.
        password2 = attrs.pop("password2", None)
        if password != password2:
            raise serializers.ValidationError({"password2": "Пароли не совпадают"})
        return attrs

    def create(self, validated_data: dict[str, Any]) -> User:
        """Создаёт пользователя с захешированным паролем.

        ``create_user`` сам вызывает ``set_password``; ``objects.create``
        записал бы пароль открытым текстом.
        """
        return User.objects.create_user(**validated_data)


class ReviewSerializer(serializers.ModelSerializer):
    """Отзыв. Автор берётся из запроса, а не из тела — иначе кто угодно
    мог бы писать отзывы от чужого имени."""

    author = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Review
        fields = ("id", "author", "rating", "comment", "created_at")
        read_only_fields = ("id", "created_at")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Проверяет право на отзыв и отсутствие дубля.

        Правило живёт в ``reviews.services.can_review`` — здесь только
        вызов, чтобы логика не разъехалась с моделью и админкой. Проверка
        дубля повторяет ``UniqueConstraint``: без неё клиент получил бы
        500 на IntegrityError вместо понятного 400.
        """
        user = self.context["request"].user
        product = self.context["product"]
        if not can_review(user, product):
            raise serializers.ValidationError(
                "Отзыв можно оставить после оформления заказа с этим товаром."
            )
        if Review.objects.filter(product=product, user=user).exists():
            raise serializers.ValidationError("Вы уже оставили отзыв на этот товар.")
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Review:
        """Сохраняет отзыв, подставляя товар и автора из контекста.

        Ни ``product``, ни ``user`` клиент не присылает: иначе можно было бы
        писать отзывы от чужого имени. ``save()`` модели не вызывает
        ``full_clean()``, поэтому правило покупки продублировано
        в :meth:`validate`.
        """
        return Review.objects.create(
            product=self.context["product"],
            user=self.context["request"].user,
            **validated_data,
        )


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
        """Проверяет телефон тем же правилом, что и форма заказа.

        Правило живёт в ``orders.validators``: копия в двух местах рано
        или поздно разъедется. Django-исключение переводим в DRF-ошибку,
        иначе клиент получит 500 вместо 400.
        """
        try:
            return validate_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class OrderCancelSerializer(serializers.Serializer):
    """Тело ``PATCH /api/orders/<id>/``.

    По ТЗ через API заказ можно только отменить, поэтому ``status``
    принимает единственное значение: ``ChoiceField`` сам вернёт 400
    на попытку «оплатить» заказ клиентским запросом.
    """

    status = serializers.ChoiceField(
        choices=[Order.Status.CANCELLED],
        required=False,
        default=Order.Status.CANCELLED,
    )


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


class CartAddSerializer(serializers.Serializer):
    """Тело ``POST /api/cart/``: что положить и сколько.

    Отдельный класс от ``CartSerializer``, потому что вход и выход
    корзины — разные структуры: клиент присылает id и количество,
    а в ответ получает позиции с названиями, ценами и итогом.
    """

    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(required=False, min_value=1, default=1)


class CartUpdateSerializer(serializers.Serializer):
    """Тело ``PATCH /api/cart/``: новое количество для позиции.

    ``min_value=0``: ноль — это «удалить позицию», отрицательное
    количество отбивается как ошибка ввода.
    """

    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=0)
