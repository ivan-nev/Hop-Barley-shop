"""Модели заказов."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from users.models import User


class Order(models.Model):
    """Заказ пользователя."""

    #: Заполняется аннотацией ``Count("items")`` в админке: обычная
    #: аннотация-подсказка для mypy, поле в базе не создаёт.
    items_count: int

    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает оплаты"
        PAID = "paid", "Оплачен"
        SHIPPED = "shipped", "Отправлен"
        DELIVERED = "delivered", "Доставлен"
        CANCELLED = "cancelled", "Отменён"

    class PaymentMethod(models.TextChoices):
        CARD_ONLINE = "card_online", "Оплата картой онлайн"
        CASH_ON_DELIVERY = "cash_on_delivery", "Оплата при получении"

    user = models.ForeignKey(
        User,
        verbose_name="пользователь",
        on_delete=models.PROTECT,
        related_name="orders",
    )
    status = models.CharField(
        "статус",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    total_price = models.DecimalField(
        "итоговая стоимость",
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    payment_method = models.CharField(
        "способ оплаты",
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CARD_ONLINE,
    )
    contact_name = models.CharField("имя получателя", max_length=150)
    contact_phone = models.CharField("телефон", max_length=20)
    contact_email = models.EmailField("email для уведомлений")
    shipping_address = models.TextField("адрес доставки")
    comment = models.TextField("комментарий к заказу", blank=True)
    created_at = models.DateTimeField("создано", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "заказ"
        verbose_name_plural = "заказы"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["user", "-created_at"], name="order_user_created_idx"),
            models.Index(fields=["status", "-created_at"], name="order_status_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(total_price__gte=0),
                name="order_total_price_non_negative",
            ),
        ]

    def get_absolute_url(self) -> str:
        """Ссылка на страницу заказа в личном кабинете."""
        return reverse("orders:order-detail", kwargs={"pk": self.pk})

    @property
    def can_be_cancelled(self) -> bool:
        """Можно ли отменить заказ: пока он не отправлен и не отменён."""
        return self.status in {self.Status.PENDING, self.Status.PAID}

    def recalculate_total(self, *, save: bool = True) -> Decimal:
        """Пересчитывает ``total_price`` по позициям заказа.

        Сумма считается в Python, а не через ``Sum(F("price") * F("quantity"))``:
        в SQLite произведение ``DECIMAL × INTEGER`` возвращается как ``float``
        и теряет точность (например, ``696.8000000000001``). Позиций в заказе
        немного, поэтому построчный проход по ``Decimal`` дешевле ошибки в деньгах.

        :param save: сохранять ли новое значение в базу.
        :return: актуальная итоговая стоимость.
        """
        if not self.pk:
            self.total_price = Decimal("0.00")
            return self.total_price

        total = sum(
            (item.subtotal for item in self.items.all()),
            start=Decimal("0.00"),
        )
        self.total_price = total
        if save:
            type(self).objects.filter(pk=self.pk).update(
                total_price=self.total_price,
            )
        return self.total_price

    def __str__(self) -> str:
        if not self.created_at:
            return f"Заказ №{self.pk}" if self.pk else "Новый заказ"
        return f"Заказ №{self.pk} от {self.created_at:%d.%m.%Y}"


class OrderItem(models.Model):
    """Позиция заказа.

    Хранит снапшот цены и названия товара на момент оформления, чтобы
    изменения в каталоге не искажали историю заказов.
    """

    order = models.ForeignKey(
        Order,
        verbose_name="заказ",
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "products.Product",
        verbose_name="товар",
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    product_name = models.CharField("название на момент заказа", max_length=255)
    price = models.DecimalField(
        "цена за единицу",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    quantity = models.PositiveIntegerField(
        "количество",
        validators=[MinValueValidator(1)],
    )

    class Meta:
        verbose_name = "позиция заказа"
        verbose_name_plural = "позиции заказа"
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=["order", "product"],
                name="unique_order_item",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="order_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="order_item_price_non_negative",
            ),
        ]

    @property
    def subtotal(self) -> Decimal:
        """Стоимость позиции: цена за единицу × количество."""
        return self.price * self.quantity

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Фиксирует название товара, если снапшот не задан явно."""
        if not self.product_name and self.product_id:
            self.product_name = self.product.name
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.product_name} × {self.quantity}"
