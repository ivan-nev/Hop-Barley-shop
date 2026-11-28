"""Формы приложения ``orders``."""

from __future__ import annotations

import re
from typing import Any

from django import forms
from django.core.exceptions import ValidationError

from orders.models import Order
from users.models import User


class CheckoutForm(forms.Form):
    """Данные доставки и оплаты для оформления заказа.

    Почему ``forms.Form``, а не ``ModelForm``: форма описывает не одну запись
    в базе, а набор данных, из которых потом появятся ``Order`` и несколько
    ``OrderItem``. К тому же часть проверок вообще не про поля формы
    («хватает ли товара на складе») — ими занимается ``orders.services``.
    """

    contact_name = forms.CharField(
        label="Имя получателя",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    contact_phone = forms.CharField(
        label="Телефон",
        max_length=20,
        widget=forms.TextInput(
            attrs={"autocomplete": "tel", "placeholder": "+7 999 123-45-67"},
        ),
    )
    contact_email = forms.EmailField(
        label="Email для уведомлений",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    shipping_address = forms.CharField(
        label="Адрес доставки",
        widget=forms.Textarea(
            attrs={"rows": 3, "autocomplete": "street-address"},
        ),
    )
    comment = forms.CharField(
        label="Комментарий к заказу",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    payment_method = forms.ChoiceField(
        label="Способ оплаты",
        choices=Order.PaymentMethod.choices,
        initial=Order.PaymentMethod.CARD_ONLINE,
        widget=forms.RadioSelect,
    )

    def __init__(
        self,
        *args: Any,
        user: User | None = None,
        **kwargs: Any,
    ) -> None:
        """Принимает пользователя, чтобы подставить его данные в поля.

        Вьюха передаст сюда ``self.request.user`` — форма не должна сама
        лезть в ``request``, иначе её нельзя будет переиспользовать
        (например, в API на шаге 11).
        """
        super().__init__(*args, **kwargs)
        if user is not None and user.is_authenticated and not self.is_bound:
            # TODO 14: подставить значения, чтобы человек не набирал заново
            #   имя:  user.get_full_name() or user.username
            #   email: user.email
            #   как:  self.fields["contact_name"].initial = ...
            #   Проверка `not self.is_bound` важна: на повторной отправке
            #   формы мы обязаны показать то, что человек ввёл, а не initial.
            self.fields["contact_name"].initial = user.get_full_name() or user.username
            self.fields["contact_email"].initial = user.email

    def clean_contact_phone(self) -> str:
        """Проверка телефона.

        Сам ``CharField`` проверяет только длину строки, поэтому
        «позвоните мне» пройдёт валидацию. Нам нужно, чтобы в номере было
        достаточно цифр: «+7 (999) 123-45-67» — подходит, «12345» — нет.
        """
        value = self.cleaned_data["contact_phone"]
        # TODO 15: посчитать digits = re.sub(r"\D", "", value)
        #   если len(digits) < 10 — поднять ValidationError("Укажите номер телефона")
        #   вернуть value (как человек написал), а не digits: в заказе
        #   телефон должен выглядеть так, как его ввели
        if len(re.sub(r"\D", "", value)) < 10:
            raise ValidationError("Укажите номер телефона")
        return value
