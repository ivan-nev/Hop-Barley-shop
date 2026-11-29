"""Вьюхи корзины.

Корзина не требует входа: посетитель может собирать её анонимно, корзина
привязана к сессии браузера. Логин понадобится только на шаге оформления
заказа, где корзина превращается в ``Order``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpRequest, HttpResponse, HttpResponseBase
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import DetailView, FormView, TemplateView, View

from orders.cart import Cart
from orders.forms import CheckoutForm
from orders.models import Order
from orders.services import CheckoutError, create_order_from_cart
from products.models import Product
from users.models import User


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


class CheckoutView(LoginRequiredMixin, FormView):
    """Оформление заказа: форма → заказ → очистка корзины → «спасибо».

    Заказ создаётся только для авторизованного пользователя: ``Order.user``
    обязательное поле, иначе заказ некуда показать в личном кабинете.
    Гостю ``LoginRequiredMixin`` покажет форму входа с ``?next=/checkout/``
    и после входа вернёт обратно — корзина к этому моменту уже ждёт его
    в сессии (это мы проверили на прошлом шаге).
    """

    template_name = "orders/checkout.html"
    form_class = CheckoutForm

    def dispatch(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> HttpResponseBase:
        # Проверка стоит до формы: незачем заполнять адрес доставки, если
        # заказывать нечего. И на POST тоже — иначе запрос можно отправить
        # руками и получить заказ без позиций.
        if len(Cart(request)) == 0:
            messages.error(request, "Корзина пуста")
            return redirect("orders:cart-detail")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self) -> dict[str, Any]:
        """Передаёт пользователя в форму, чтобы та подставила имя и email."""
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Добавляет в шаблон сводку по корзине (справа от формы)."""
        context = super().get_context_data(**kwargs)
        items = list(Cart(self.request))
        context["cart_items"] = items
        context["cart_total"] = sum(
            (item["total_price"] for item in items),
            start=Decimal("0.00"),
        )
        return context

    def form_valid(self, form: CheckoutForm) -> HttpResponse:  # type: ignore[override]
        """Форма прошла валидацию — создаём заказ.

        Ошибки бизнес-логики (товар кончился, снят с продажи) приходят
        не из формы, а из сервиса, поэтому ловим их здесь и показываем
        как ошибку формы — человек остаётся на странице со своими данными,
        ничего не набирая заново.
        """
        cart = Cart(self.request)
        try:
            order = create_order_from_cart(
                cart=cart,
                # cast: LoginRequiredMixin гарантирует User, mypy этого не знает.
                user=cast(User, self.request.user),
                data=form.cleaned_data,
            )
        except CheckoutError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)

        # Корзину чистим только после успешного создания заказа: если
        # почистить раньше, при ошибке человек останется и без заказа,
        # и без товаров.
        cart.clear()
        messages.success(self.request, f"Заказ №{order.pk} оформлен")
        return redirect("orders:checkout-done", pk=order.pk)


class CheckoutDoneView(LoginRequiredMixin, DetailView):
    """Страница «спасибо»: итог только что оформленного заказа."""

    template_name = "orders/checkout_done.html"
    context_object_name = "order"

    def get_queryset(self):
        """Только свои заказы.

        Не ``Order.objects.all()``: иначе, подставив в адрес чужой номер,
        любой зарегистрированный пользователь увидел бы чужой заказ
        с адресом и телефоном. Чужой pk просто не найдётся → 404.
        """
        return Order.objects.filter(user=cast(User, self.request.user))


class OrderDetailView(LoginRequiredMixin, DetailView):
    """Страница одного заказа из истории покупок."""

    template_name = "orders/order_detail.html"
    context_object_name = "order"

    def get_queryset(self):
        # Фильтр по user обязателен: без него по адресу /orders/5/ любой
        # зарегистрированный пользователь увидел бы чужой заказ с адресом
        # и телефоном. На чужой pk отвечаем 404, а не 403 — так мы не
        # подтверждаем даже факт существования заказа.
        # prefetch_related("items") избавляет шаблон от отдельного запроса
        # на каждую позицию (N+1).
        return Order.objects.filter(
            user=cast(User, self.request.user)
        ).prefetch_related("items")
