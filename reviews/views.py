"""Представления приложения ``reviews``."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, HttpResponseBase
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import CreateView

from products.models import Product
from reviews.forms import ReviewForm
from reviews.models import Review


class ReviewCreateView(LoginRequiredMixin, CreateView):
    """Создание отзыва о товаре.
    """

    model = Review
    form_class = ReviewForm
    template_name = "reviews/review_form.html"

    def dispatch(self, request, *args, **kwargs) -> HttpResponseBase:
        """Находит товар и не даёт оставить второй отзыв.

        :return: ответ view либо редирект на страницу товара.
        """
        self.product: Product = get_object_or_404(
            Product.objects.active(), slug=kwargs["slug"]
        )
        # request.user здесь ещё может быть AnonymousUser — .is_authenticated
        # обязателен, иначе запрос с анонимом упадёт на фильтрации по user.
        if request.user.is_authenticated and Review.objects.filter(
            product=self.product,
            user=request.user,
        ).exists():
            messages.info(request, "Вы уже оставили отзыв об этом товаре.")
            return redirect(self.product)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self) -> dict[str, Any]:
        """Добавляет в форму автора и товар.

        :return: аргументы для ``ReviewForm``.
        """
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        kwargs["product"] = self.product
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Добавляет товар в контекст отдельной страницы формы.

        :return: контекст шаблона.
        """
        context = super().get_context_data(**kwargs)
        context["product"] = self.product
        return context

    # ignore ниже — из-за стабов: у ModelFormMixin там ModelForm[_M],
    # а с реальным Django наша подпись (конкретная форма) совместима.
    def form_valid(self, form: ReviewForm) -> HttpResponse:  # type: ignore[override]
        """Сохраняет отзыв и хвалит автора.

        :param form: провалидированная форма.
        :return: редирект на страницу товара.
        """
        response = super().form_valid(form)
        messages.success(self.request, "Спасибо! Отзыв опубликован.")
        return response

    def get_success_url(self) -> str:
        """Возвращает адрес страницы товара.

        :return: URL вида ``/product/<slug>/``.
        """
        return self.product.get_absolute_url()
