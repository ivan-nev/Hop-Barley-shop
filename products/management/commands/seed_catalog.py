"""Наполняет каталог демо-категориями, товарами и изображениями.

Запуск:

    python manage.py seed_catalog              # добавить недостающее
    python manage.py seed_catalog --no-images  # без генерации картинок
    python manage.py seed_catalog --force      # перерисовать картинки

Команда идемпотентна: повторный запуск не создаёт дубликаты, потому что
категории и товары ищутся по естественному ключу (имя + родитель),
а не по количеству строк в таблице. Это важно: сиды часто гоняют
по нескольку раз и на разных базах (SQLite локально, PostgreSQL в CI).
"""

from __future__ import annotations

from typing import Any

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from products.demo_images import render_product_image
from products.models import Category, Product, ProductImage

# Естественный ключ товара — пара (категория, название), поэтому в данных
# ниже имена уникальны в пределах своей категории.
CATALOG: list[dict[str, Any]] = [
    {
        "name": "Пиво",
        "children": [
            {
                "name": "Светлое",
                "products": [
                    {
                        "name": "Лагер «Золотая долина»",
                        "price": "249.00",
                        "stock": 48,
                        "subtitle": "0,5 л · 4,8 % · светлый лагер",
                        "description": (
                            "Классический лагер с мягкой солодовой сладостью "
                            "и чистым хмелевым финалом. Варится из светлого "
                            "пильзенского солода и хмеля Жатецкий."
                        ),
                        "top": "#f7c948",
                        "bottom": "#a86a05",
                        "accent": "#7a4b00",
                        "shape": "bottle",
                    },
                    {
                        "name": "Пилснер «Утренний бриз»",
                        "price": "219.00",
                        "stock": 0,
                        "subtitle": "0,5 л · 4,4 % · пилснер",
                        "description": (
                            "Сухой и освежающий пилснер с заметной хмелевой "
                            "горечью. Хорошо идёт после долгой прогулки. "
                            "Сейчас весь тираж распродан."
                        ),
                        "top": "#bfe3f5",
                        "bottom": "#3f7fa8",
                        "accent": "#12405c",
                        "shape": "glass",
                    },
                    {
                        "name": "Сезонный эль «Осенний лист»",
                        "price": "289.00",
                        "stock": 20,
                        "is_active": False,
                        "subtitle": "0,5 л · 5,2 % · сезонный эль",
                        "description": (
                            "Осенний эль с карамельным солодом и пряностями. "
                            "Снят с продажи до следующего сезона — товар "
                            "оставлен в базе как пример неактивной позиции."
                        ),
                        "top": "#e8c07d",
                        "bottom": "#8a5a1a",
                        "accent": "#3a2100",
                        "shape": "bottle",
                    },
                ],
            },
            {
                "name": "Тёмное",
                "products": [
                    {
                        "name": "Стаут «Ночной портер»",
                        "price": "279.00",
                        "stock": 36,
                        "subtitle": "0,5 л · 6,1 % · стаут",
                        "description": (
                            "Плотный стаут с нотами жареного кофе и тёмного "
                            "шоколада. Подавать при температуре 10–12 °C, "
                            "хорош с десертами."
                        ),
                        "top": "#4a4a5a",
                        "bottom": "#14141c",
                        "accent": "#8b6b2f",
                        "shape": "bottle",
                    },
                    {
                        "name": "Портер «Тёмный шоколад»",
                        "price": "299.00",
                        "stock": 24,
                        "subtitle": "0,5 л · 5,6 % · портер",
                        "description": (
                            "Бархатистый портер с какао-бобами и ванилью. "
                            "Мягкая горечь и долгий шоколадный финал."
                        ),
                        "top": "#5b3b28",
                        "bottom": "#241009",
                        "accent": "#c98a4b",
                        "shape": "glass",
                    },
                ],
            },
            {
                "name": "Пшеничное и IPA",
                "products": [
                    {
                        "name": "Вайцен «Пшеничный закат»",
                        "price": "259.00",
                        "stock": 40,
                        "subtitle": "0,5 л · 5,0 % · вайцен",
                        "description": (
                            "Пшеничное пиво с ароматом банана и гвоздики, "
                            "облачное и мягкое. Немецкая классика баварских "
                            "пивоварен."
                        ),
                        "top": "#fbe3a1",
                        "bottom": "#e0952f",
                        "accent": "#6b3f00",
                        "shape": "glass",
                    },
                    {
                        "name": "IPA «Хмельной ветер»",
                        "price": "319.00",
                        "stock": 30,
                        "subtitle": "0,5 л · 6,5 % · индийский светлый эль",
                        "description": (
                            "Агрессивно охмелённый IPA: цитрус, смородина "
                            "и хвоя. Горечь 60 IBU — для тех, кто любит "
                            "«пожёстче»."
                        ),
                        "top": "#a8d5a2",
                        "bottom": "#2f6b3a",
                        "accent": "#d7f5a0",
                        "shape": "bottle",
                    },
                ],
            },
            {
                "name": "Безалкогольное",
                "products": [
                    {
                        "name": "Безалкогольный лагер «Тихий вечер»",
                        "price": "199.00",
                        "stock": 50,
                        "subtitle": "0,5 л · 0,0 % · безалкогольный лагер",
                        "description": (
                            "Тот же вкус лагера, но без алкоголя: солод, "
                            "лёгкая хмелевая горчинка и никакого похмелья."
                        ),
                        "top": "#cfe8ef",
                        "bottom": "#5f93a8",
                        "accent": "#1d4a5c",
                        "shape": "bottle",
                    },
                ],
            },
        ],
    },
    {
        "name": "Закуски",
        "children": [
            {
                "name": "Снеки",
                "products": [
                    {
                        "name": "Орехи к пиву, солёные",
                        "price": "129.00",
                        "stock": 100,
                        "subtitle": "150 г · миндаль, кешью, арахис",
                        "description": (
                            "Смесь обжаренных орехов с морской солью. "
                            "Классическая закуска к светлому пиву."
                        ),
                        "top": "#e0b083",
                        "bottom": "#8a5a31",
                        "accent": "#402312",
                        "shape": "pack",
                    },
                    {
                        "name": "Чипсы из батата",
                        "price": "149.00",
                        "stock": 80,
                        "subtitle": "120 г · обжарены во фритюре",
                        "description": (
                            "Тонкие ломтики батата с морской солью. "
                            "Сладковатые, хрустящие, не жирные."
                        ),
                        "top": "#f6b26b",
                        "bottom": "#b45309",
                        "accent": "#5b2503",
                        "shape": "pack",
                    },
                    {
                        "name": "Сухарики ржаные с чесноком",
                        "price": "99.00",
                        "stock": 120,
                        "subtitle": "100 г · ржаной хлеб",
                        "description": (
                            "Ржаные сухарики с чесноком и травами. "
                            "Хороши и к пиву, и к супу."
                        ),
                        "top": "#d9c6a5",
                        "bottom": "#7a5c38",
                        "accent": "#33230f",
                        "shape": "pack",
                    },
                ],
            },
            {
                "name": "Сыры",
                "products": [
                    {
                        "name": "Сыр копчёный «Дымок»",
                        "price": "349.00",
                        "stock": 25,
                        "subtitle": "200 г · копчёный полутвёрдый",
                        "description": (
                            "Полутвёрдый сыр холодного копчения. "
                            "Плотная текстура, выраженный дымный аромат."
                        ),
                        "top": "#f5deb3",
                        "bottom": "#c99a4b",
                        "accent": "#5a3a10",
                        "shape": "pack",
                    },
                    {
                        "name": "Косичка чечил",
                        "price": "259.00",
                        "stock": 30,
                        "subtitle": "150 г · солёный чечил",
                        "description": (
                            "Плетёный солёный сыр с волокнистой текстурой. "
                            "К пиву — с сушёным чесноком."
                        ),
                        "top": "#faf0d7",
                        "bottom": "#cbb489",
                        "accent": "#6b5124",
                        "shape": "pack",
                    },
                ],
            },
        ],
    },
    {
        "name": "Наборы",
        "children": [
            {
                "name": "Пивные боксы",
                "products": [
                    {
                        "name": "Набор «Пивной вечер»",
                        "price": "1290.00",
                        "stock": 15,
                        "subtitle": "6 бутылок + 2 закуски",
                        "description": (
                            "Шесть бутылок бестселлеров (лагер, вайцен, IPA) "
                            "и две закуски на выбор. Готовая коробка "
                            "для пятничного вечера."
                        ),
                        "top": "#c9a227",
                        "bottom": "#5c3b0a",
                        "accent": "#f0d27a",
                        "shape": "pack",
                    },
                    {
                        "name": "Набор «Знакомство с пивоварней»",
                        "price": "1890.00",
                        "stock": 10,
                        "subtitle": "8 бутылок + бокал + гид по стилям",
                        "description": (
                            "Восемь разных стилей от светлого до стаута, "
                            "фирменный бокал и печатный гид. Лучший подарок "
                            "начинающему пивному гурману."
                        ),
                        "top": "#9bc1bc",
                        "bottom": "#2f4f4f",
                        "accent": "#e8f4f2",
                        "shape": "pack",
                    },
                    {
                        "name": "Набор «Тёмное настроение»",
                        "price": "1490.00",
                        "stock": 12,
                        "subtitle": "4 стаута + шоколад + сыр",
                        "description": (
                            "Четыре тёмных сорта, горький шоколад 70 % "
                            "и копчёный сыр. Для тех, кто любит плотное "
                            "и жареное."
                        ),
                        "top": "#6b5b95",
                        "bottom": "#1f1b2e",
                        "accent": "#d8cfe8",
                        "shape": "pack",
                    },
                ],
            },
        ],
    },
]

GALLERY_FRAMES = {
    "bottle": (
        ("glass", 1, "в бокале"),
        ("bottle", 2, "этикетка"),
    ),
    "glass": (
        ("glass", 1, "у бара"),
        ("pack", 2, "подача"),
    ),
    "pack": (
        ("pack", 1, "содержимое"),
    ),
}


class Command(BaseCommand):
    """Создаёт демо-каталог и рисует изображения товаров."""

    help = "Наполняет каталог демо-категориями, товарами и изображениями."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--no-images",
            action="store_true",
            help="не генерировать изображения (нужно, если Pillow недоступен)",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="перерисовать изображения у уже существующих товаров",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        with_images: bool = not options["no_images"]
        force: bool = options["force"]

        category_count = 0
        product_count = 0
        image_count = 0

        # transaction.atomic гарантирует: при ошибке в данных каталог
        # не останется наполовину созданным.
        with transaction.atomic():
            for block in CATALOG:
                root, created = Category.objects.get_or_create(
                    name=block["name"],
                    parent=None,
                )
                category_count += int(created)
                for group in block["children"]:
                    child, created = Category.objects.get_or_create(
                        name=group["name"],
                        parent=root,
                    )
                    category_count += int(created)
                    for data in group["products"]:
                        product, created = self._create_product(child, data)
                        product_count += int(created)
                        if with_images and (created or force):
                            image_count += self._attach_images(
                                product, data, replace=force
                            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Категорий добавлено: {category_count}. "
                f"Товаров добавлено: {product_count}. "
                f"Изображений создано: {image_count}."
            )
        )

    def _create_product(self, category: Category, data: dict[str, Any]) -> tuple[Product, bool]:
        """Создаёт товар, если его ещё нет. Возвращает (товар, был_ли_создан)."""
        product, created = Product.objects.get_or_create(
            name=data["name"],
            category=category,
            defaults={
                "price": data["price"],
                "stock": data["stock"],
                "description": data["description"],
                "is_active": data.get("is_active", True),
            },
        )
        if created:
            self.stdout.write(f"  + {category} / {product.name}")
        return product, created

    def _attach_images(
        self, product: Product, data: dict[str, Any], *, replace: bool = False
    ) -> int:
        """Рисует главное фото и кадры галереи. Возвращает число файлов.

        :param replace: перерисовать существующие фото (запуск с --force).
            Старые файлы и строки галереи удаляются: иначе Pillow сохранит
            новый файл рядом со старым, и у товара окажется два комплекта
            снимков, а место на диске будет занято дважды.
        """
        shape = data.get("shape", "bottle")
        created = 0

        if replace:
            for existing in product.images.all():
                existing.image.delete(save=False)
                existing.delete()
            if product.image:
                product.image.delete(save=False)

        raw = render_product_image(
            title=data["name"],
            subtitle=data["subtitle"],
            top=data["top"],
            bottom=data["bottom"],
            accent=data["accent"],
            shape=shape,
        )
        # Имя файла строим от slug: оно стабильно, поэтому повторный
        # запуск с --force перезапишет файл, а не наплодит копий.
        product.image.save(f"{product.slug}.jpg", ContentFile(raw), save=True)
        created += 1

        for position, (frame_shape, variant, caption) in enumerate(
            GALLERY_FRAMES.get(shape, ())
        ):
            raw = render_product_image(
                title=data["name"],
                subtitle=data["subtitle"],
                top=data["top"],
                bottom=data["bottom"],
                accent=data["accent"],
                shape=frame_shape,
                variant=variant,
            )
            ProductImage.objects.create(
                product=product,
                image=ContentFile(raw, name=f"{product.slug}-{position + 1}.jpg"),
                alt=f"{data['name']} — {caption}",
                position=position,
            )
            created += 1

        return created
