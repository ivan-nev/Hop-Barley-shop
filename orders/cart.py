"""Корзина покупателя, которая хранится в сессии.

Корзина — это словарь вида ``{"<product_id>": <количество>}``, например
``{"1": 2, "7": 1}``: две штуки товара с id=1 и одна штука товара с id=7.

Пары «ключ → значение» — это то, что умеет хранить сессия: строка → число.
Объекты ``Product`` туда положить нельзя: сессия сериализуется в JSON,
и Django упадёт с ``TypeError: Object of type Product is not JSON
serializable``. Поэтому в корзине лежат только id, а сами товары
подтягиваются из базы в момент показа.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Iterator

from django.conf import settings

from products.models import Product

if TYPE_CHECKING:
    from django.http import HttpRequest


class Cart:
    """Корзина текущего посетителя. Живёт столько же, сколько его сессия.

    Как это работает
    ----------------
    1. ``Cart(request)`` достаёт словарь из ``request.session["cart"]``
       (или создаёт пустой).
    2. Вьюха вызывает ``add`` / ``update`` / ``remove`` — состав меняется
       в памяти.
    3. Каждое изменение заканчивается ``save()`` — иначе Django не узнает,
       что сессию надо переписать, и корзина «потеряется» при следующем
       запросе.

    Пример::

        cart = Cart(request)
        cart.add(product, quantity=2)
        len(cart)              # 2 — всего штук
        cart.get_total_price() # Decimal("199.98")
    """

    def __init__(self, request: HttpRequest) -> None:
        self.session = request.session
        cart = self.session.get(settings.CART_SESSION_ID)
        if cart is None:
            # Первый заход: создаём пустую корзину прямо в сессии.
            cart = self.session[settings.CART_SESSION_ID] = {}
        self.cart = cart

    # ------------------------------------------------------------------
    # Служебное
    # ------------------------------------------------------------------

    def save(self) -> None:
        """Записывает текущее состояние корзины в сессию.

        Две строки, но обе обязательны:

        * ``self.session[settings.CART_SESSION_ID] = self.cart`` —
          «корзина изменилась, вот новая версия»;
        * ``self.session.modified = True`` — «сессию нужно сохранить».

        Второй пункт — главный подвох. Django сохраняет сессию, только если
        писал в неё *через сам объект сессии*. А мы весь запрос меняем
        вложенный словарь ``self.cart`` и кладём его обратно тем же
        объектом — Django видит «ничего не изменилось» и молча не пишет
        в базу. Корзина работает до перезагрузки страницы и пропадает.
        """
        self.session[settings.CART_SESSION_ID] = self.cart
        self.session.modified = True

    # ------------------------------------------------------------------
    # Изменение состава
    # ------------------------------------------------------------------

    def add(self, product: Product, quantity: int = 1) -> None:
        """Добавляет товар в корзину, накапливая количество.

        * Ключ словаря — ``str(product.id)``, а не ``product.id``:
          в JSON ключи всегда строки, и после перезагрузки страницы
          ``cart["1"]`` и ``cart[1]`` — это разные ключи, то есть дубли.
        * Если товар уже в корзине — количество **суммируется**
          (``5``, потом ещё ``2`` → ``7``), а не перезаписывается.
        * Количество нельзя поднять выше остатка: ``product.stock``.
        * Ноль и отрицательные значения отбрасываем: ``min()`` с нулём
          оставил бы в корзине строку с количеством ``0``, а отрицательное
          количество проходит дальше в ``__len__``, и Python падает с
          ``ValueError: __len__() should return >= 0``.

        :param product: товар из базы.
        :param quantity: сколько штук добавить (по умолчанию 1).
        """
        quantity = int(quantity)
        if quantity <= 0 or product.stock <= 0:
            # Добавлять нечего: пусть вьюха решает, что сказать человеку.
            return

        product_id = str(product.id)
        self.cart[product_id] = min(
            self.cart.get(product_id, 0) + quantity,
            product.stock,
        )
        self.save()

    def remove(self, product: Product) -> None:
        """Убирает товар из корзины полностью.

        ``pop(..., None)`` вместо ``del``: товара может уже не быть
        в корзине (двойной клик по «Удалить», две вкладки), и падать
        с ``KeyError`` из-за этого не нужно.

        :param product: товар, который убираем.
        """
        self.cart.pop(str(product.id), None)
        self.save()

    def update(self, product: Product, quantity: int) -> None:
        """Меняет количество товара в корзине.

        * ``quantity <= 0`` → товар удаляется из корзины (человек ввёл 0
          в поле количества — это и есть «удалить»);
        * иначе количество записывается, но не больше ``product.stock``;
          если остаток стал нулевым, позиция тоже удаляется.

        :param product: товар из базы.
        :param quantity: новое количество.
        """
        quantity = min(int(quantity), product.stock)
        if quantity <= 0:
            # remove() сам вызывает save(), поэтому здесь второй раз не надо.
            self.remove(product)
            return

        self.cart[str(product.id)] = quantity
        # save() обязателен в обеих ветках: без него Django не узнает,
        # что сессию надо переписать, и новое количество потеряется.
        self.save()

    def clear(self) -> None:
        """Очищает корзину целиком (пригодится после оформления заказа).

        ``self.cart.clear()`` меняет тот же словарь, на который смотрит
        сессия, поэтому после него обязателен ``save()``.
        """
        self.cart.clear()
        self.save()

    # ------------------------------------------------------------------
    # Показ
    # ------------------------------------------------------------------

    def __iter__(self) -> Iterator[dict[str, Any]]:
        """Отдаёт позиции корзины вместе с товарами из базы.

        TODO 6 — самое интересное.

        Товары нельзя тянуть по одному в цикле (``Product.objects.get(...)``
        на каждую позицию) — это N+1 запрос к базе. Нужно один запрос:

        * собери id всех товаров корзины;
        * ``products = Product.objects.filter(id__in=ids)``;
        * преврати результат в словарь «id → товар». Удобный инструмент:
          ``QuerySet.in_bulk()`` — возвращает ``{pk: объект}``.
          Внимание: ключи там ``int``, а в ``self.cart`` — ``str``.

        Для каждой позиции отдавай словарь ровно с такими ключами,
        потому что на них рассчитывает шаблон::

            {
                "product": <объект Product>,
                "quantity": 2,                    # int
                "total_price": Decimal("199.98"), # цена × количество
            }

        Подвох 1: ключи ``self.cart`` — строки (``"2"``), а ``in_bulk()``
        возвращает словарь с ключами ``int`` (``2``). ``products.get("2")``
        вернёт ``None`` для всех позиций, и корзина всегда будет пустой —
        без единой ошибки в логах.

        Подвох 2: товар могли удалить из каталога, пока он лежал в корзине.
        Тогда объекта в словаре не будет — такую позицию просто пропускаем
        (``continue``), иначе в шаблоне вылезет ``None.price``.
        """
        products = Product.objects.filter(id__in=self.cart.keys()).in_bulk()
        for product_id, quantity in self.cart.items():
            product = products.get(int(product_id))
            if product is None:
                continue
            quantity = int(quantity)
            yield {
                "product": product,
                "quantity": quantity,
                "total_price": product.price * quantity,
            }

    def __len__(self) -> int:
        """Сколько всего штук товара в корзине.

        Не «сколько разных товаров», а сумма количеств: 2 планшета плюс
        1 мышка — это 3, а не 2. Именно это число показывают в шапке сайта
        рядом со словом «Корзина».

        ``int()`` — страховка от негативных значений: ``__len__`` обязан
        вернуть неотрицательное число, иначе Python бросит
        ``ValueError: __len__() should return >= 0``.
        """
        return sum(int(quantity) for quantity in self.cart.values())

    def get_total_price(self) -> Decimal:
        """Стоимость всей корзины.

        Считаем через ``__iter__``, чтобы не дублировать формулу
        «цена × количество». Деньги — только ``Decimal``, никогда
        ``float``: ``0.1 + 0.2 != 0.3`` в дробных числах, а в бухгалтерии
        это недопустимо.

        :return: сумма по всем позициям корзины.
        """
        return sum(
            (item["total_price"] for item in self),
            start=Decimal("0.00"),
        )

    def __bool__(self) -> bool:
        """``if cart:`` — «корзина не пуста».
        """
        return bool(self.cart)


def cart_items_count(request: HttpRequest) -> int:
    """Сколько всего штук товара в корзине: число для счётчика в шапке.

    Считает то же, что ``len(Cart(request))``, но не создаёт корзину:
    если в сессии ключа нет, возвращает ``0`` и ничего не записывает.
    Разница важна, потому что контекстный процессор выполняется на каждой
    странице — иначе любой заход анонимного посетителя порождал бы запись
    сессии с пустой корзиной.
    """
    stored = request.session.get(settings.CART_SESSION_ID)
    if not stored:
        return 0
    return sum(int(quantity) for quantity in stored.values())
