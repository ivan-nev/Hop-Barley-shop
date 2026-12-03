"""Бизнес-правила для отзывов."""

from __future__ import annotations

from orders.models import Order, OrderItem
from products.models import Product
from users.models import User

#: Статусы заказа, при которых отзыв уже разрешён.
#:
#: ``PENDING`` («Ожидает оплаты») включён намеренно: именно в этот статус
#: попадает только что оформленный заказ, и отзыв можно оставить сразу,
#: не дожидаясь оплаты. Отменённый заказ по-прежнему права на отзыв не даёт.
PURCHASED_STATUSES: tuple[str, ...] = (
    Order.Status.PENDING,
    Order.Status.PAID,
    Order.Status.SHIPPED,
    Order.Status.DELIVERED,
)


def can_review(user: User, product: Product) -> bool:
    """Проверяет, имеет ли пользователь право оставить отзыв на товар.

    Отзыв разрешён сразу после оформления заказа: в заказах пользователя
    должна быть позиция с этим товаром, а заказ — в статусе «ожидает оплаты»,
    «оплачен», «отправлен» или «доставлен». Отменённый заказ права на отзыв
    не даёт.

    :param user: пользователь, который пытается оставить отзыв.
    :param product: товар, на который пишется отзыв.
    :return: ``True``, если отзыв разрешён.
    """
    if not user or not user.is_authenticated or not user.pk or not product.pk:
        return False

    return OrderItem.objects.filter(
        order__user=user,
        order__status__in=PURCHASED_STATUSES,
        product=product,
    ).exists()
