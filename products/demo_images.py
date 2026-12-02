"""Генерация демо-изображений для каталога.

Картинки рисуются через Pillow: градиентный фон, силуэт бутылки/бокала/
упаковки и подпись с названием товара. Так витрину можно наполнить без
фотографий и без скачивания файлов из интернета.

Модуль ничего не знает про Django-модели — на вход текст и цвета,
на выход байты JPEG. Поэтому его легко проверить и переиспользовать.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

SIZE = 800
BRAND = "H O P  &  B A R L E Y"

# Шрифты ищем в стандартных местах: Windows, Linux, macOS.
# Arial и DejaVu поддерживают кириллицу, поэтому подписи на русском читаемы.
# В slim-образе Debian шрифт ставит Dockerfile: без него Pillow берёт
# встроенный шрифт без кириллицы, и подписи превращаются в квадраты.
FONT_BOLD_CANDIDATES = (
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
)
FONT_REGULAR_CANDIDATES = (
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
)

_fallback_reported = False


def load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Подбирает первый доступный шрифт нужного размера.

    Если ни один файл не найден, возвращается встроенный шрифт Pillow:
    картинка не сломается, но кириллицы в нём нет. Молчать об этом нельзя —
    такая тишина уже один раз превратила витрину в набор квадратов,
    поэтому при первом откате пишем предупреждение в лог.
    """
    global _fallback_reported

    candidates = FONT_BOLD_CANDIDATES if bold else FONT_REGULAR_CANDIDATES
    for path in candidates:
        if path.exists():
            return ImageFont.truetype(str(path), size=size)

    if not _fallback_reported:
        _fallback_reported = True
        logger.warning(
            "TTF-шрифт с кириллицей не найден, подписи на картинках будут "
            "нечитаемыми. Искали: %s. Поставьте fonts-dejavu-core: это "
            "делает Dockerfile.",
            ", ".join(str(path) for path in candidates),
        )
    return ImageFont.load_default(size=size)


def _shift(rgb: tuple[int, ...], factor: float) -> tuple[int, int, int]:
    """Осветляет (factor > 1) или затемняет (factor < 1) цвет."""
    red, green, blue = rgb[:3]
    return (
        max(0, min(255, round(red * factor))),
        max(0, min(255, round(green * factor))),
        max(0, min(255, round(blue * factor))),
    )


def _blend(
    start: tuple[int, ...],
    end: tuple[int, ...],
    ratio: float,
) -> tuple[int, int, int]:
    """Смешивает два цвета: ratio=0 — start, ratio=1 — end."""
    red, green, blue = (
        round(a + (b - a) * ratio) for a, b in zip(start[:3], end[:3])
    )
    return (red, green, blue)


def wrap_text(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    draw: ImageDraw.ImageDraw,
    max_width: int,
) -> list[str]:
    """Разбивает строку на строки, которые влезают в max_width пикселей.

    В отличие от textwrap, здесь измеряется реальная ширина в пикселях
    для конкретного шрифта — иначе подпись выезжает за край картинки.
    """
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _draw_bottle(
    draw: ImageDraw.ImageDraw,
    accent: tuple[int, int, int, int],
    dark: tuple[int, int, int, int],
) -> None:
    """Бутылка: корпус, горлышко, крышка, блик и этикетка."""
    draw.rounded_rectangle([330, 300, 470, 720], radius=60, fill=dark)
    draw.rounded_rectangle([376, 170, 424, 340], radius=22, fill=dark)
    draw.rounded_rectangle([366, 132, 434, 180], radius=14, fill=accent)
    draw.rounded_rectangle([352, 350, 374, 700], radius=11, fill=(255, 255, 255, 42))
    draw.rounded_rectangle([336, 430, 464, 610], radius=18, fill=accent)
    draw.rounded_rectangle([360, 460, 440, 480], radius=10, fill=(255, 255, 255, 120))
    draw.rounded_rectangle([360, 500, 420, 512], radius=6, fill=(255, 255, 255, 90))


def _draw_glass(
    draw: ImageDraw.ImageDraw,
    accent: tuple[int, int, int, int],
    dark: tuple[int, int, int, int],
) -> None:
    """Бокал: стенки, пиво внутри, пена и ножка."""
    draw.polygon(
        [(292, 270), (508, 270), (474, 706), (326, 706)],
        fill=(255, 255, 255, 55),
        outline=(255, 255, 255, 150),
        width=5,
    )
    draw.polygon(
        [(314, 352), (486, 352), (458, 694), (342, 694)],
        fill=accent,
    )
    draw.ellipse([306, 316, 494, 396], fill=(255, 255, 255, 235))
    draw.rounded_rectangle([378, 706, 422, 748], radius=8, fill=dark)
    draw.ellipse([330, 738, 470, 766], fill=dark)


def _draw_pack(
    draw: ImageDraw.ImageDraw,
    accent: tuple[int, int, int, int],
    dark: tuple[int, int, int, int],
) -> None:
    """Упаковка/набор: коробка с лентой и горлышком бутылки сверху."""
    draw.rounded_rectangle([370, 200, 430, 320], radius=18, fill=dark)
    draw.rounded_rectangle([362, 172, 438, 214], radius=12, fill=accent)
    draw.rounded_rectangle([296, 300, 504, 706], radius=26, fill=dark)
    draw.rectangle([378, 300, 422, 706], fill=accent)
    draw.rectangle([296, 462, 504, 506], fill=accent)
    draw.rounded_rectangle([320, 560, 480, 580], radius=10, fill=(255, 255, 255, 90))
    draw.rounded_rectangle([320, 600, 440, 616], radius=8, fill=(255, 255, 255, 60))


SHAPES = {
    "bottle": _draw_bottle,
    "glass": _draw_glass,
    "pack": _draw_pack,
}


def render_product_image(
    *,
    title: str,
    subtitle: str,
    top: str,
    bottom: str,
    accent: str,
    shape: str = "bottle",
    variant: int = 0,
) -> bytes:
    """Рисует карточку товара и возвращает JPEG в байтах.

    :param title: название товара — крупная подпись снизу.
    :param subtitle: объём/вес и краткая характеристика.
    :param top: цвет градиента сверху (hex).
    :param bottom: цвет градиента снизу (hex).
    :param accent: цвет этикетки и ленты (hex).
    :param shape: "bottle", "glass" или "pack".
    :param variant: 0 — основной кадр, 1 и 2 — кадры для галереи
        (чуть темнее и чуть светлее, чтобы фото в галерее отличались).
    """
    top_rgb = ImageColor.getrgb(top)
    bottom_rgb = ImageColor.getrgb(bottom)
    if variant == 1:
        top_rgb, bottom_rgb = _shift(top_rgb, 0.82), _shift(bottom_rgb, 0.72)
    elif variant == 2:
        top_rgb, bottom_rgb = _shift(top_rgb, 1.12), _shift(bottom_rgb, 1.18)

    # Фон: рисуем по одной горизонтальной линии, плавно меняя цвет.
    image = Image.new("RGBA", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    for y in range(SIZE):
        color = _blend(top_rgb, bottom_rgb, y / (SIZE - 1))
        draw.line([(0, y), (SIZE, y)], fill=(*color, 255))

    # Мягкие круги-подсветки: отдельный слой с прозрачностью.
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse([-180, -260, 420, 320], fill=(255, 255, 255, 26))
    glow_draw.ellipse([420, 470, 1080, 1000], fill=(255, 255, 255, 20))
    image = Image.alpha_composite(image, glow)
    draw = ImageDraw.Draw(image)

    accent_rgba = (*ImageColor.getrgb(accent), 255)
    dark_rgba = (24, 22, 20, 255)
    SHAPES.get(shape, _draw_bottle)(draw, accent_rgba, dark_rgba)

    # Тёмная плашка под подписи, чтобы белый текст читался на любом фоне.
    plate = Image.new("RGBA", (SIZE, 250), (12, 14, 18, 172))
    image.alpha_composite(plate, (0, SIZE - 250))
    draw = ImageDraw.Draw(image)

    brand_font = load_font(24, bold=True)
    title_font = load_font(44, bold=True)
    subtitle_font = load_font(26)

    draw.text((48, 40), BRAND, font=brand_font, fill=(255, 255, 255, 225))

    lines = wrap_text(title, title_font, draw, SIZE - 96)[:2]
    y = SIZE - 196
    for line in lines:
        draw.text((48, y), line, font=title_font, fill=(255, 255, 255, 255))
        y += 56
    draw.text((48, y + 10), subtitle, font=subtitle_font, fill=(226, 226, 226, 235))

    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=85, optimize=True)
    return buffer.getvalue()
