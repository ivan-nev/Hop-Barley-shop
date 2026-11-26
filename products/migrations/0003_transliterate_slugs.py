"""Переводит существующие слаги категорий и товаров на латиницу."""

from __future__ import annotations

from django.db import migrations, models
from django.utils.text import slugify

#: Копия таблицы из ``products/utils.py``: миграция должна оставаться
#: самодостаточной и не зависеть от кода приложения, который меняется.
TRANSLIT_MAP: dict[str, str] = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def _to_latin(value: str) -> str:
    """Транслитерирует строку, не трогая латиницу и цифры."""
    return "".join(TRANSLIT_MAP.get(char, char) for char in value.lower())


def transliterate_slugs(apps, schema_editor) -> None:
    """Переписывает slug всех категорий и товаров, разрешая коллизии."""
    for model_name in ("Category", "Product"):
        model = apps.get_model("products", model_name)
        for obj in model.objects.all():
            base = slugify(_to_latin(obj.name))[:255] or model_name.lower()
            candidate = base
            counter = 2
            while (
                model.objects.filter(slug=candidate).exclude(pk=obj.pk).exists()
            ):
                suffix = f"-{counter}"
                candidate = f"{base[: 255 - len(suffix)]}{suffix}"
                counter += 1
            if obj.slug != candidate:
                model.objects.filter(pk=obj.pk).update(slug=candidate)


class Migration(migrations.Migration):
    """Данные + отказ от unicode в пользу чистого латинского slug."""

    dependencies = [
        ("products", "0002_alter_category_slug_alter_product_slug"),
    ]

    operations = [
        # Обратной миграции нет: кириллические слаги не восстанавливаем,
        # они ломали URL и требовали процентного кодирования.
        migrations.RunPython(transliterate_slugs, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="category",
            name="slug",
            field=models.SlugField(
                blank=True, max_length=255, unique=True, verbose_name="slug"
            ),
        ),
        migrations.AlterField(
            model_name="product",
            name="slug",
            field=models.SlugField(
                blank=True, max_length=255, unique=True, verbose_name="slug"
            ),
        ),
    ]
