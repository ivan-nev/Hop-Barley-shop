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
    # Письмо уходит на contact_email заказа, а не на order.user.email:
    # человек мог указать другой адрес для уведомлений.
    send_mail(
        subject=f"Заказ №{order.pk} принят",
        message=customer_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[order.contact_email],
    )

    # Менеджеру нужны контакты клиента: по ним он звонит и уточняет доставку.
    manager_body = (
        f"Новый заказ №{order.pk} на сумму {order.total_price:.2f} ₽.\n\n"
        f"{_items_text(order)}\n\n"
        f"Клиент: {order.contact_name}\n"
        f"Телефон: {order.contact_phone}\n"
        f"Email: {order.contact_email}\n"
        f"Способ оплаты: {order.get_payment_method_display()}\n"
        f"Адрес доставки: {order.shipping_address}\n"
        f"Комментарий: {order.comment or '—'}\n"
    )
    send_mail(
        subject=f"Новый заказ №{order.pk}",
        message=manager_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[settings.MANAGER_EMAIL],
    )
