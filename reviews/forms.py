"""Формы приложения ``reviews``."""

from __future__ import annotations

from typing import Any

from django import forms

from products.models import Product
from reviews.models import Review
from reviews.services import can_review
from users.models import User

#: Варианты оценки для виджета: целые числа от 1 до 5.
RATING_CHOICES: tuple[tuple[int, str], ...] = tuple(
    (value, str(value)) for value in range(1, 6)
)


class ReviewForm(forms.ModelForm):
    """Форма отзыва об уже купленном товаре.

    Автор и товар передаются в ``__init__``: форма сама проверяет право
    на отзыв и сама проставляет связи при сохранении, поэтому view
    остаётся тонким.
    """

    class Meta:
        model = Review
        fields = ("rating", "comment")
        widgets = {
            "rating": forms.RadioSelect(choices=RATING_CHOICES),
            "comment": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Как вам товар?"}
            ),
        }
        labels = {"rating": "Оценка", "comment": "Комментарий"}

    def __init__(
        self,
        *args: Any,
        user: User,
        product: Product,
        **kwargs: Any,
    ) -> None:
        """Запоминает автора и товар, затем строит форму.

        :param user: автор отзыва.
        :param product: товар, о котором пишут отзыв.
        """
        self.user = user
        self.product = product
        super().__init__(*args, **kwargs)

    def clean(self) -> dict[str, Any]:
        """Проверяет, что пользователь действительно покупал этот товар.

        :return: очищенные данные формы.
        :raises ValidationError: если покупки не было — ошибка покажется
            над формой, а не превратится в 500.
        """
        cleaned_data = super().clean() or {}
        if not can_review(self.user, self.product):
            raise forms.ValidationError(
                "Оставить отзыв можно только после покупки этого товара."
            )
        return cleaned_data

    def save(self, commit: bool = True) -> Review:
        """Сохраняет отзыв, проставляя автора и товар.

        :param commit: False — вернуть объект, не записывая его в базу.
        :return: объект отзыва.
        """
        review = super().save(commit=False)
        review.user = self.user
        review.product = self.product
        if commit:
            review.save()
        return review
