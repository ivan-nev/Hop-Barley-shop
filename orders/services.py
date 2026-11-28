"""Бизнес-логика оформления заказа.

Вьюха должна заниматься только HTTP: принять форму, отдать ответ.
Всё, что «делает заказ» — проверки остатков, запись в базу, списание
со склада, письма — живёт здесь. Так эту операцию можно вызвать и из
веб-вьюхи, и из API (шаг 11), не копируя код и не расходясь в правилах.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db import transaction

from orders.cart import Cart
from orders.emails import send_order_created_emails
from orders.models import Order, OrderItem
from products.models import Product
from users.models import User


class CheckoutError(Exception):
    """Ошибка оформления, которую нужно показать человеку, а не в 500."""


class ProductUnavailable(CheckoutError):
    """Товар из корзины сняли с продажи."""

    def __init__(self, product: Product) -> None:
        self.product = product
        super().__init__(
            f"«{product.name}» снят с продажи — уберите его из корзины",
        )


class InsufficientStock(CheckoutError):
    """На складе меньше, чем человек положил в корзину."""

    def __init__(self, product: Product, available: int, requested: int) -> None:
        self.product = product
        self.available = available
        self.requested = requested
        super().__init__(
            f"«{product.name}»: в наличии {available} шт., "
            f"в корзине {requested} — уменьшите количество",
        )


@dataclass(frozen=True)
class CartLine:
    """Одна позиция будущего заказа: товар и сколько его взять."""

    product: Product
    quantity: int


def collect_lines(cart: Cart) -> list[CartLine]:
    """Превращает корзину в список позиций, отсеивая снятые с продажи.

    Остатки здесь не проверяем: между этой проверкой и записью в базу
    товар может купить кто-то другой. Проверка остатков должна быть
    внутри транзакции и под блокировкой — см. ``create_order_from_cart``.
    """
    lines: list[CartLine] = []
    for item in cart:
        product: Product = item["product"]
        if not product.is_active:
            raise ProductUnavailable(product)
        lines.append(CartLine(product=product, quantity=item["quantity"]))
    return lines


@transaction.atomic
def create_order_from_cart(
    *,
    cart: Cart,
    user: User,
    data: dict[str, Any],
) -> Order:
    """Создаёт заказ из корзины: позиции, списание остатков, письма.

    Всё происходит в одной транзакции: если на середине что-то упадёт
    (например, не хватило товара), база останется как была — без заказа
    с половиной позиций и без списанного склада.

    :param cart: корзина текущего запроса.
    :param user: кто оформляет заказ (``Order.user`` обязателен).
    :param data: ``form.cleaned_data`` из ``CheckoutForm``.
    :return: созданный заказ.
    :raises CheckoutError: если оформить нельзя (нет товара, не хватает).
    """
    lines = collect_lines(cart)
    if not lines:
        raise CheckoutError("Корзина пуста")

    # TODO 16: перечитай товары из базы под блокировкой и проверь остатки.
    locked = {
      product.pk: product
      for product in Product.objects.select_for_update().filter(
          pk__in=[line.product.pk for line in lines],
      )
    }
    #   Затем по каждой строке:
    for line in lines:
        if line.product.pk not in locked:
            raise CheckoutError(line.product)
        if line.quantity > locked[line.product.pk].stock:
            raise InsufficientStock(product=line.product, available=locked[line.product.pk].stock, requested=line.quantity)
    #   - line.quantity > locked[line.product.pk].stock → InsufficientStock(...)

    #
    #   Зачем select_for_update: между «человек смотрел корзину» и «нажал
    #   Оформить» другой покупатель мог забрать последнюю штуку. Блокировка
    #   заставит второй запрос подождать, пока первый не закончит транзакцию,
    #   и проверка остатков увидит уже актуальные числа.
    #   На SQLite блокировки нет (там запись и так сериализуется), на
    #   PostgreSQL из шага 12 это заработает по-настоящему.

    # создай заказ.
    order = Order.objects.create(
      user=user,
      contact_name=data["contact_name"],
      contact_phone=data["contact_phone"],
      contact_email=data["contact_email"],
      shipping_address=data["shipping_address"],
      comment=data["comment"],
      payment_method=data["payment_method"],
    )
    #   total_price пока не заполняй — посчитаем ниже по позициям.

    # TODO 18: создай позиции со снапшотом.
    OrderItem.objects.bulk_create([
      OrderItem(
          order=order,
          product=line.product,
          product_name=line.product.name,
          price=line.product.price,
          quantity=line.quantity,
      )
      for line in lines
    ])
    #   product_name и price — именно снапшот: завтра товар переименуют или
    #   подорожают, а в истории заказа должно остаться то, что человек
    #   реально покупал. Обрати внимание: bulk_create не вызывает save()
    #   у моделей, поэтому product_name заполняем руками.

    # TODO 19: спиши остатки.
    for line in lines:
        product = locked[line.product.pk]
        product.stock -= line.quantity
        product.save(update_fields=["stock"])
    #   Переменную `product` из цикла наружу не выноси: это отдельная
    #   строка заказа, а не «тот самый товар».

    # TODO 20: посчитай итог по позициям, а не по корзине.
    order.recalculate_total()
    #   Метод уже написан в модели: он складывает subtotal позиций
    #   в Decimal и сохраняет total_price.

    # TODO 21: поставь письма в очередь на отправку после коммита.
    transaction.on_commit(lambda: send_order_created_emails(order))
    #   Без on_commit письмо уйдёт сразу, ещё до COMMIT: если после него
    #   транзакция откатится, клиент получит подтверждение несуществующего
    #   заказа.

    raise NotImplementedError("TODO 16-21: создание заказа ещё не реализовано")
