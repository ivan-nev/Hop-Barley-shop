"""Формы приложения ``users``."""

from __future__ import annotations

from django import forms
from django.contrib.auth.forms import UserCreationForm

from users.models import User


class RegisterForm(UserCreationForm):
    """Регистрация нового покупателя.

    ``UserCreationForm`` из Django уже умеет главное: два поля пароля,
    проверку их совпадения и ``validate_password`` (минимальная длина,
    слишком простые пароли, похожесть на логин). Нам остаётся добавить
    email, имя и телефон — без них не оформить доставку.
    """

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name", "phone")

    def clean_email(self) -> str:
        """Email уникален, причём без учёта регистра.

        ``unique=True`` в модели сравнивает строки как есть: ``ivan@mail.ru``
        и ``Ivan@mail.ru`` пройдут как разные значения, хотя это один ящик.
        Поэтому проверяем через ``__iexact``, а сохраняем в нижнем регистре.
        """
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "Пользователь с таким email уже зарегистрирован",
            )
        return email


class ProfileForm(forms.ModelForm):
    """Редактирование своего профиля.

    Логин и пароль здесь не меняются осознанно: для пароля есть отдельная
    страница с вводом старого, а логин — это идентификатор для входа,
    и менять его в общей форме слишком легко случайно.
    """

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")

    def clean_email(self) -> str:
        """Свой email оставить можно, чужой занять — нет."""
        email = self.cleaned_data["email"].strip().lower()
        duplicates = User.objects.filter(email__iexact=email).exclude(
            pk=self.instance.pk,
        )
        if duplicates.exists():
            raise forms.ValidationError(
                "Этот email уже занят другим пользователем",
            )
        return email
