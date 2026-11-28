"""Вьюхи корзины.

Корзина не требует входа: посетитель может собирать её анонимно, корзина
привязана к сессии браузера. Логин понадобится только на шаге оформления
заказа, где корзина превращается в ``Order``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import TemplateView, View

from orders.cart import Cart
from products.models import Product


def _parse_quantity(raw: Any, default: int = 1) -> int:
    """Приводит значение из формы к целому числу, не падая на мусоре.

    Из ``POST`` всё приходит строкой. ``int("")`` и ``int("abc")`` бросают
    ``ValueError`` — а нам нужно вместо 500-й ошибки просто взять значение
    по умолчанию. Отрицательные числа отдаём как есть: правило «0 и меньше
    значит удалить» живёт в ``Cart.update``.

    :param raw: сырое значение из формы (может быть ``None``).
    :param default: что вернуть, если разобрать не удалось.
    :return: целое число.
    """
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


class CartDetailView(TemplateView):
    """Страница корзины.

    Готово, менять не нужно — но прочитай, что здесь происходит.
    """

    template_name = "orders/cart_detail.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        cart = Cart(self.request)
        context["cart"] = cart
        # list() — не украшение. __iter__ у Cart отдаёт генератор, а его
        # можно «прочитать» только один раз: шаблон сначала проверяет
        # `{% if cart_items %}` и только потом идёт циклом — на второй
        # попытке генератор уже пуст. list() фиксирует позиции в списке.
        items = list(cart)
        context["cart_items"] = items
        # Итог считаем по уже загруженным позициям, а не через
        # cart.get_total_price(): тот ещё раз обходит корзину и делает
        # второй запрос к таблице товаров. Товары уже в памяти — считаем их.
        context["cart_total"] = sum(
            (item["total_price"] for item in items),
            start=Decimal("0.00"),
        )
        return context


class CartAddView(View):
    """Добавляет товар в корзину. Только POST — состояние меняем."""

    def post(self, request: HttpRequest, slug: str) -> HttpResponse:
        product = get_object_or_404(Product.objects.active(), slug=slug)
        quantity = _parse_quantity(request.POST.get("quantity"), default=1)
        cart = Cart(request)

        if not product.is_available:
            messages.error(request, f"«{product.name}» нет в наличии")
        elif quantity < 1:
            # Форму можно подделать: min="1" в HTML — только подсказка
            # браузеру, запрос всё равно может прийти с quantity=-5.
            messages.error(request, "Количество должно быть не меньше 1")
        else:
            cart.add(product, quantity)
            messages.success(request, f"«{product.name}» добавлен в корзину")
        return redirect("orders:cart-detail")


class CartUpdateView(View):
    """Меняет количество товара в корзине."""

    def post(self, request: HttpRequest, slug: str) -> HttpResponse:
        # Здесь Product.objects, а не Product.objects.active(): товар могли
        # снять с продажи, пока он лежал в корзине. Убрать такую позицию
        # человек всё равно должен уметь, иначе она застрянет навсегда.
        product = get_object_or_404(Product.objects, slug=slug)
        # Если поле пустое или в нём мусор — считаем, что человек хочет 1 шт.
        quantity = _parse_quantity(request.POST.get("quantity"), default=1)
        cart = Cart(request)

        cart.update(product, quantity)
        # Сообщаем фактический результат: update мог не изменить,
        # а удалить позицию (ввели 0 или больше, чем есть на складе).
        if str(product.id) in cart.cart:
            messages.info(
                request,
                f"«{product.name}»: {cart.cart[str(product.id)]} шт. "
                f"(на складе {product.stock})",
            )
        else:
            messages.info(request, f"«{product.name}» убран из корзины")
        return redirect("orders:cart-detail")


class CartRemoveView(View):
    """Убирает товар из корзины целиком."""

    def post(self, request: HttpRequest, slug: str) -> HttpResponse:
        # Те же причины, что и в CartUpdateView: снятый с продажи товар
        # тоже должен уметь уходить из корзины.
        product = get_object_or_404(Product.objects, slug=slug)
        cart = Cart(request)

        cart.remove(product)
        messages.info(request, f"«{product.name}» удалён из корзины")
        return redirect("orders:cart-detail")
