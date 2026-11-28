"""Письма, которые уходят при оформлении заказа."""

from __future__ import annotations

from django.conf import settings
from django.core.mail import send_mail

from orders.models import Order


def _items_text(order: Order) -> str:
    """Позиции заказа одной строкой на каждую — для текстового письма."""
    return "\n".join(
        f"  {item.product_name} × {item.quantity} — {item.subtotal:.2f} ₽"
        for item in order.items.all()
    )


def send_order_created_emails(order: Order) -> None:
    """Отправляет два письма: клиенту и менеджеру.

    Вызывать только после коммита транзакции (``transaction.on_commit``):
    иначе клиент получит подтверждение заказа, который потом откатится
    из-за ошибки, и придёт выяснять, где его покупка.
    """
    customer_body = (
        f"Здравствуйте, {order.contact_name}!\n\n"
        f"Ваш заказ №{order.pk} принят.\n\n"
        f"{_items_text(order)}\n\n"
        f"Итого: {order.total_price:.2f} ₽\n"
        f"Способ оплаты: {order.get_payment_method_display()}\n"
        f"Адрес доставки: {order.shipping_address}\n\n"
        f"Спасибо, что выбрали Hop & Barley!"
    )
    # TODO 22 (часть 1): отправь это письмо клиенту.
    send_mail(
      subject=f"Заказ №{order.pk} принят",
      message=customer_body,
      from_email=settings.DEFAULT_FROM_EMAIL,
      recipient_list=[order.contact_email],
    )
    #   Обрати внимание: письмо уходит на contact_email заказа, а не на
    #   order.user.email — человек мог указать другой адрес для уведомлений.

    customer_body = (
        f"Клиент {order.contact_name}!\n\n"
        f"Оформил заказ №{order.pk} \n\n"
        f"{_items_text(order)}\n\n"
        f"Итого: {order.total_price:.2f} ₽\n"
        f"Способ оплаты: {order.get_payment_method_display()}\n"
        f"Адрес доставки: {order.shipping_address}\n\n"
    )
    # TODO 22 (часть 1): отправь это письмо клиенту.
    send_mail(
      subject=f"Заказ №{order.pk} оформлен",
      message=customer_body,
      from_email=settings.DEFAULT_FROM_EMAIL,
      recipient_list=[settings.ORDERS_EMAIL],
    )
    raise NotImplementedError("TODO 22: письма ещё не отправляются")
