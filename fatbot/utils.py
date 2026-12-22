import math
import os
import random
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from textwrap import wrap

from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    InputFile,
    FSInputFile,
    InputMediaPhoto,
    Message,
)
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from .config import ROOT

ASSETS = ROOT / "assets"

WINDOWS_FONTS = Path("C:/Windows/Fonts")
LINUX_FONTS = Path("/usr/share/fonts/truetype/dejavu")

DEJAVU = ASSETS / "DejaVuSans.ttf"
DEJAVU_BOLD = ASSETS / "DejaVuSans-Bold.ttf"
DEJAVU_SERIF_BOLD = ASSETS / "DejaVuSerif-Bold.ttf"

# заголовку нужен характер: брутальная засечка для ресторанных/легендарок
# (аналог Playfair Display) и техно-гротеск для космоса (аналог Orbitron).
# Ничего не скачиваем — берём системные, с откатом на DejaVu из репозитория.
DISPLAY_CANDIDATES = [
    WINDOWS_FONTS / "constanb.ttf",     # Constantia Bold
    WINDOWS_FONTS / "palab.ttf",        # Palatino Linotype Bold
    WINDOWS_FONTS / "georgiab.ttf",     # Georgia Bold
    LINUX_FONTS / "DejaVuSerif-Bold.ttf",
]
TECH_CANDIDATES = [
    WINDOWS_FONTS / "bahnschrift.ttf",  # вариативный, ставим Bold SemiCondensed
    WINDOWS_FONTS / "impact.ttf",
]
MONO_CANDIDATES = [
    WINDOWS_FONTS / "consolab.ttf",
    LINUX_FONTS / "DejaVuSansMono-Bold.ttf",
]
SERIF_CANDIDATES = [
    WINDOWS_FONTS / "georgiab.ttf",
    LINUX_FONTS / "DejaVuSerif-Bold.ttf",
]

NBSP = "\u00a0"
COIN_GAP = 24     # отступ монеты до цифр цены
UNIT_GAP = 12     # отступ цифр до подписи-валюты
FRAME_PAD = 18    # минимальный отступ содержимого от внутренней фаски рамки
PAPER = (232, 236, 244)


def _resolve_font(candidates: list[Path], fallback: Path) -> Path:
    for p in candidates:
        try:
            if p.exists():
                return p
        except OSError:
            continue
    return fallback


DISPLAY_BOLD = _resolve_font(DISPLAY_CANDIDATES, DEJAVU_SERIF_BOLD)
TECH_FONT = _resolve_font(TECH_CANDIDATES, DEJAVU_BOLD)
MONO_BOLD = _resolve_font(MONO_CANDIDATES, DEJAVU_BOLD)
SERIF_BOLD = _resolve_font(SERIF_CANDIDATES, DEJAVU_SERIF_BOLD)

_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(size: int, style: str = "sans") -> ImageFont.FreeTypeFont:
    """style: sans | display (засечка) | tech | mono (цифры цены) | serif (вес) | star."""
    key = (style, size)
    cached = _font_cache.get(key)
    if cached is not None:
        return cached
    path = {
        "display": DISPLAY_BOLD,
        "tech": TECH_FONT,
        "mono": MONO_BOLD,
        "serif": SERIF_BOLD,
        "star": DEJAVU_BOLD,   # ★ (U+2605) есть только здесь
    }.get(style, DEJAVU_BOLD)
    try:
        font = ImageFont.truetype(str(path), size)
        if style == "tech" and hasattr(font, "set_variation_by_name"):
            for name in ("Bold SemiCondensed", "SemiBold SemiCondensed", "SemiBold", "Bold"):
                try:
                    font.set_variation_by_name(name)
                    break
                except Exception:
                    continue
    except OSError:
        font = ImageFont.truetype(str(DEJAVU_BOLD), size)
    _font_cache[key] = font
    return font


# --------------------------------------------------------------------------
# Визуальный язык редкости. Золото держим только за легендаркой/божественной/
# абсолютом, остальным — серебро и цвет редкости: жёлтый на синей рамке читался
# как «дёшево».
# --------------------------------------------------------------------------
RARITY_VISUAL = {
    "common": {
        "name": "Ширпотреб", "icon": "nut",
        "base": ((52, 66, 92), (14, 20, 32)), "tex": "milk", "tint": (226, 238, 252),
        "frame": None, "title": "sans", "pill": (126, 140, 158), "ink": (16, 20, 28),
        "price": PAPER, "coin": (198, 208, 222), "star": (186, 200, 218),
    },
    "rare": {
        "name": "Домашний", "icon": "house",
        "base": ((26, 78, 62), (8, 26, 22)), "tex": "bokeh", "tint": (150, 240, 190),
        "frame": None, "title": "sans", "pill": (44, 170, 128), "ink": (6, 28, 22),
        "price": PAPER, "coin": (198, 214, 206), "star": (120, 245, 200),
    },
    "epic": {
        "name": "Элитный", "icon": "gem",
        "base": ((62, 30, 104), (14, 6, 30)), "tex": "facets", "tint": (178, 128, 255),
        "frame": None, "title": "sans", "pill": (146, 84, 216), "ink": (26, 10, 44),
        "price": (238, 240, 250), "coin": (206, 200, 224), "star": (196, 150, 255),
    },
    "legendary": {
        "name": "Ресторанный", "icon": "crown",
        "base": ((92, 62, 16), (18, 12, 4)), "tex": "foil", "tint": (246, 206, 112),
        "frame": (212, 168, 78), "title": "display", "pill": (206, 152, 40),
        "ink": (44, 28, 4), "price": (255, 214, 116), "coin": (250, 206, 108),
        "star": (255, 214, 110),
    },
    "mythic": {
        "name": "Легендарный", "icon": "flame",
        "base": ((96, 24, 16), (16, 4, 4)), "tex": "ember", "tint": (255, 138, 62),
        "frame": (198, 92, 54), "title": "display", "pill": (214, 74, 42),
        "ink": (44, 10, 6), "price": (255, 222, 196), "coin": (208, 120, 74),
        "star": (255, 158, 96),
    },
    "divine": {
        "name": "Божественный", "icon": "halo",
        "base": ((214, 196, 158), (128, 108, 70)), "tex": "marble", "tint": (246, 234, 208),
        "frame": (236, 218, 176), "title": "display", "pill": (232, 216, 178),
        "ink": (52, 42, 12), "price": (255, 238, 176), "coin": (250, 214, 132),
        "star": (255, 248, 214),
    },
    "cosmic": {
        "name": "Космический", "icon": "planet",
        "base": ((26, 20, 72), (4, 4, 16)), "tex": "nebula", "tint": (146, 120, 255),
        "frame": (92, 176, 255), "title": "tech", "pill": (92, 100, 214),
        "ink": (10, 12, 52), "price": (240, 246, 255), "coin": (196, 214, 238),
        "star": (150, 176, 255),
    },
    "void": {
        "name": "Бездонный", "icon": "hole",
        "base": ((18, 10, 40), (2, 1, 8)), "tex": "vortex", "tint": (156, 92, 255),
        "frame": (146, 88, 255), "title": "tech", "pill": (76, 46, 130),
        "ink": (12, 6, 26), "price": (234, 238, 250), "coin": (176, 162, 208),
        "star": (188, 138, 255),
    },
    "absolute": {
        "name": "Абсолют", "icon": "star8",
        "base": ((16, 14, 28), (2, 2, 8)), "tex": "starlight", "tint": (255, 214, 120),
        "frame": (255, 216, 118), "title": "tech", "pill": (250, 196, 84),
        "ink": (56, 34, 2), "price": (255, 238, 186), "coin": (250, 206, 108),
        "star": (255, 236, 150),
    },
}

RARITY_STARS = {"common": 1, "rare": 2, "epic": 3, "legendary": 4, "mythic": 5,
                "divine": 6, "cosmic": 7, "void": 8, "absolute": 9}


# --------------------------------------------------------------------------
# низкоуровневые помощники
# --------------------------------------------------------------------------
def _text_w(dr: ImageDraw.ImageDraw, text: str, font, tracking: int = 0) -> int:
    """Ширина ровно та, что нарисует _draw_tracked: сумма textlength по символам.
    Раньше мерили по bbox, из-за чего текст с трекингом уезжал за край карточки."""
    if not text:
        return 0
    return dr.textlength(text, font=font) + tracking * max(0, len(text) - 1)


def _draw_tracked(dr: ImageDraw.ImageDraw, xy, text: str, font, fill, tracking: int = 0):
    """Трекинг вручную: ни DejaVu, ни Consolas не умеют letter-spacing."""
    x, y = xy
    if tracking == 0:
        dr.text((x, y), text, font=font, fill=fill)
        return
    for ch in text:
        dr.text((x, y), ch, font=font, fill=fill)
        x += dr.textlength(ch, font=font) + tracking


def _center_tracked(dr, cx: float, y: float, text: str, font, fill, tracking: int = 0):
    _draw_tracked(dr, (cx - _text_w(dr, text, font, tracking) / 2, y), text, font, fill, tracking)


def _shade(color: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * k))) for c in color)


def _inset(box, n: float):
    return (box[0] + n, box[1] + n, box[2] - n, box[3] - n)


def _rounded_mask(size: tuple[int, int], box, radius: float) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


_radial_cache: dict[float, Image.Image] = {}


def _radial_mask(size: tuple[int, int], falloff: float = 2.2) -> Image.Image:
    src = _radial_cache.get(falloff)
    if src is None:
        src = Image.new("L", (64, 64))
        px = src.load()
        for j in range(64):
            dy = (j - 31.5) / 31.5
            for i in range(64):
                dx = (i - 31.5) / 31.5
                r = (dx * dx + dy * dy) ** 0.5
                px[i, j] = int(255 * max(0.0, 1.0 - min(1.0, r)) ** falloff)
        _radial_cache[falloff] = src
    return src.resize(size, Image.LANCZOS)


def _paste_radial(layer: Image.Image, cx: float, cy: float, r: float,
                  color: tuple[int, int, int], alpha: int, falloff: float = 2.2) -> None:
    d = int(r * 2)
    m = _radial_mask((d, d), falloff).point(lambda v: int(v * alpha / 255))
    x = max(0, min(layer.width - d, int(cx - r)))
    y = max(0, min(layer.height - d, int(cy - r)))
    layer.paste(Image.new("RGBA", (d, d), color), (x, y), m)


def _drop_shadow(img: Image.Image, draw_fn, offset=(4, 5), blur: int = 5,
                 alpha: int = 205) -> Image.Image:
    """Чёткая тень вниз-вправо без свечения: цифры должны читаться, а не светиться."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    layer = layer.transform(img.size, Image.AFFINE, (1, 0, -offset[0], 0, 1, -offset[1]))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha / 255)))
    return Image.alpha_composite(img, layer)


def _glow(img: Image.Image, draw_fn, blur: int, alpha: int, offset=(0, 0),
          passes: int = 2) -> Image.Image:
    """Мягкое свечение — только для плашки и иконок, не для цифр."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    if offset != (0, 0):
        layer = layer.transform(img.size, Image.AFFINE, (1, 0, -offset[0], 0, 1, -offset[1]))
    layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha / 255)))
    halo = layer.filter(ImageFilter.GaussianBlur(blur))
    for _ in range(passes):
        img = Image.alpha_composite(img, halo)
        img = Image.alpha_composite(img, layer)
    return img


# --------------------------------------------------------------------------
# текстуры фона
# --------------------------------------------------------------------------
def _texture(img: Image.Image, kind: str, tint, seed: str) -> Image.Image:
    w, h = img.size
    rnd = random.Random(seed)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    if kind == "milk":                                    # брызги молока + пузырьки
        for _ in range(64):
            x, y = rnd.uniform(-60, w + 60), rnd.uniform(-60, h + 60)
            r = rnd.uniform(20, 110)
            d.ellipse([x - r, y - r * 0.55, x + r, y + r * 0.55],
                      fill=tint + (rnd.randint(8, 22),))
        soft = layer.filter(ImageFilter.GaussianBlur(18))
        img = Image.alpha_composite(img, soft)
        ring = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring)
        for _ in range(38):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            r = rnd.uniform(5, 17)
            rd.ellipse([x - r, y - r, x + r, y + r], outline=tint + (rnd.randint(70, 140),), width=2)
            rd.arc([x - r, y - r, x + r, y + r], 190, 305, fill=(255, 255, 255, 170), width=2)
        return Image.alpha_composite(img, ring)

    if kind == "bokeh":
        for _ in range(34):
            x, y = rnd.uniform(-40, w + 40), rnd.uniform(-40, h + 40)
            r = rnd.uniform(40, 150)
            d.ellipse([x - r, y - r, x + r, y + r], fill=tint + (rnd.randint(8, 20),))
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(26)))
        ring = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring)
        for _ in range(14):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            r = rnd.uniform(18, 46)
            rd.ellipse([x - r, y - r, x + r, y + r], outline=tint + (rnd.randint(50, 110),), width=2)
        return Image.alpha_composite(img, ring)

    if kind == "facets":                                 # кристаллические грани
        for _ in range(52):
            x, y = rnd.uniform(-60, w + 60), rnd.uniform(-60, h + 60)
            L = rnd.uniform(50, 240)
            a = rnd.uniform(0, math.pi * 2)
            pts = [(x, y),
                   (x + math.cos(a) * L, y + math.sin(a) * L),
                   (x + math.cos(a + 1.9) * L * 0.7, y + math.sin(a + 1.9) * L * 0.7)]
            d.polygon(pts, fill=_shade(tint, rnd.uniform(0.7, 1.5)) + (rnd.randint(22, 52),))
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(2)))
        edges = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ed = ImageDraw.Draw(edges)
        for _ in range(26):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            ed.line([(x, y), (x + rnd.uniform(-160, 160), y + rnd.uniform(-110, 110))],
                    fill=_shade(tint, 1.6) + (rnd.randint(40, 90),), width=1)
        return Image.alpha_composite(img, edges)

    if kind == "foil":                                   # мятная золотая фольга
        for _ in range(190):
            x, y = rnd.uniform(-80, w + 80), rnd.uniform(-80, h + 80)
            L = rnd.uniform(40, 190)
            a = rnd.uniform(0, math.pi * 2)
            x2, y2 = x + math.cos(a) * L, y + math.sin(a) * L
            k = rnd.choice((1.45, 1.2, 0.92, 0.72, 0.55))
            d.polygon([(x, y), (x2, y2), (x2 + rnd.uniform(-30, 30), y2 + rnd.uniform(-30, 30))],
                      fill=_shade(tint, k) + (rnd.randint(26, 74),))
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(4)))
        spec = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(spec)
        for _ in range(16):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            sd.line([(x, y), (x + rnd.uniform(-220, 220), y + rnd.uniform(-70, 70))],
                    fill=(255, 246, 214, rnd.randint(50, 110)), width=rnd.randint(2, 6))
        return Image.alpha_composite(img, spec.filter(ImageFilter.GaussianBlur(7)))

    if kind == "ember":                                  # угли: трещины + искры
        veins = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        vd = ImageDraw.Draw(veins)
        paths = []
        for _ in range(11):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            pts = [(x, y)]
            for _ in range(rnd.randint(4, 10)):
                x += rnd.uniform(-110, 110)
                y += rnd.uniform(-70, 70)
                pts.append((x, y))
            paths.append(pts)
            vd.line(pts, fill=(255, 146, 58, 190), width=rnd.randint(3, 7), joint="curve")
        img = Image.alpha_composite(img, veins.filter(ImageFilter.GaussianBlur(9)))
        img = Image.alpha_composite(img, veins)
        core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(core)
        for pts in paths:
            cd.line(pts, fill=(255, 226, 168, 130), width=1)
        for _ in range(70):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            r = rnd.uniform(0.8, 2.6)
            cd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 190, 120, rnd.randint(70, 190)))
        return Image.alpha_composite(img, core)

    if kind == "marble":                                 # мрамор / античное золото
        for _ in range(9):
            x, y = -60.0, rnd.uniform(-40, h + 40)
            pts = [(x, y)]
            while x < w + 80:
                x += rnd.uniform(60, 130)
                y += rnd.uniform(-90, 90)
                pts.append((x, y))
            col = (250, 242, 220) if rnd.random() < 0.55 else (108, 86, 52)
            d.line(pts, fill=col + (rnd.randint(60, 120),), width=rnd.randint(4, 13), joint="curve")
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(5)))
        fine = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fine)
        for _ in range(14):
            x, y = -60.0, rnd.uniform(0, h)
            pts = [(x, y)]
            while x < w + 80:
                x += rnd.uniform(50, 110)
                y += rnd.uniform(-60, 60)
                pts.append((x, y))
            fd.line(pts, fill=(255, 250, 236, rnd.randint(40, 90)), width=1)
        return Image.alpha_composite(img, fine.filter(ImageFilter.GaussianBlur(2)))

    if kind == "nebula":                                 # туманности + звёздная пыль
        for _ in range(10):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            r = rnd.uniform(90, 280)
            col = rnd.choice(((126, 84, 255), (62, 112, 255), (92, 208, 255), (255, 122, 200)))
            d.ellipse([x - r, y - r * 0.8, x + r, y + r * 0.8], fill=col + (rnd.randint(26, 62),))
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(64)))
        band = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(band).polygon(
            [(-100, h * 0.62), (w + 100, h * 0.1), (w + 100, h * 0.34), (-100, h * 0.88)],
            fill=(190, 200, 255, 26))
        img = Image.alpha_composite(img, band.filter(ImageFilter.GaussianBlur(40)))
        return _starfield(img, rnd, count=460, big=12)

    if kind == "vortex":                                 # чёрная дыра
        cx, cy = w * 0.5, h * 0.46
        for i in range(8):
            rx = 70 + i * 78
            ry = rx * 0.4
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                      outline=tint + (max(10, 74 - i * 7),), width=rnd.randint(2, 5))
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(6)))
        hole = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        _paste_radial(hole, cx, cy, 190, (0, 0, 0, 255), 255, falloff=1.5)
        img = Image.alpha_composite(img, hole)
        ring = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring)
        rd.ellipse([cx - 150, cy - 62, cx + 150, cy + 62], outline=(226, 190, 255, 210), width=4)
        img = Image.alpha_composite(img, ring.filter(ImageFilter.GaussianBlur(5)))
        img = Image.alpha_composite(img, ring)
        return _starfield(img, rnd, count=260, big=7)

    if kind == "starlight":                              # глубокий космос + золотые вспышки
        for _ in range(5):
            _paste_radial(layer, rnd.uniform(0, w), rnd.uniform(0, h),
                          rnd.uniform(160, 330), (250, 206, 108), rnd.randint(40, 84), falloff=2.6)
        for _ in range(4):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            r = rnd.uniform(80, 220)
            col = rnd.choice(((120, 90, 255), (70, 130, 255)))
            d.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=col + (rnd.randint(18, 40),))
        img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(46)))
        return _starfield(img, rnd, count=520, big=14, warm=True)

    return img


def _starfield(img: Image.Image, rnd: random.Random, count: int, big: int,
               warm: bool = False) -> Image.Image:
    w, h = img.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        r = rnd.uniform(0.5, 1.9)
        col = (255, 236, 200) if warm and rnd.random() < 0.35 else (255, 255, 255)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (rnd.randint(50, 225),))
    for _ in range(big):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        s = rnd.uniform(9, 26)
        col = (255, 240, 210) if warm else (235, 242, 255)
        d.line([(x - s, y), (x + s, y)], fill=col + (120,), width=1)
        d.line([(x, y - s), (x, y + s)], fill=col + (120,), width=1)
        d.ellipse([x - 1.8, y - 1.8, x + 1.8, y + 1.8], fill=col + (255,))
    return Image.alpha_composite(img, layer)


def _card_grit(img: Image.Image, box, radius: float, spec: dict, seed: str) -> Image.Image:
    """Грязь и фактура прямо на карточке: звёзды внутри космоса, зерно бумаги,
    искры в углях. Иначе стекло выглядит как идеально ровный div."""
    size = img.size
    rnd = random.Random(seed + "|grit")
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    kind = spec["tex"]

    if kind in ("nebula", "vortex", "starlight"):
        for _ in range(3):
            _paste_radial(layer, rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3]),
                          rnd.uniform(90, 190), spec["tint"], 24)
        for _ in range(200):
            x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3])
            r = rnd.uniform(0.6, 1.8)
            col = (255, 240, 210) if kind == "starlight" else (232, 240, 255)
            d.ellipse([x - r, y - r, x + r, y + r], fill=col + (rnd.randint(45, 175),))
        for _ in range(7):
            x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3])
            s = rnd.uniform(7, 17)
            d.line([(x - s, y), (x + s, y)], fill=(235, 242, 255, 80), width=1)
            d.line([(x, y - s), (x, y + s)], fill=(235, 242, 255, 80), width=1)
    elif kind == "ember":
        for _ in range(130):
            x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3])
            r = rnd.uniform(0.7, 2.2)
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 172, 92, rnd.randint(30, 110)))
    elif kind == "foil":
        for _ in range(80):  # фактура ткани/фольги
            x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3])
            L = rnd.uniform(40, 170)
            a = rnd.uniform(0, math.pi)
            d.line([(x, y), (x + math.cos(a) * L, y + math.sin(a) * L)],
                   fill=(255, 240, 200, rnd.randint(8, 20)), width=1)
    elif kind == "marble":
        for _ in range(6):
            x, y = -50.0, rnd.uniform(box[1], box[3])
            pts = [(x, y)]
            while x < box[2] + 60:
                x += rnd.uniform(70, 150)
                y += rnd.uniform(-70, 70)
                pts.append((x, y))
            d.line(pts, fill=(255, 248, 230, rnd.randint(8, 18)), width=rnd.randint(2, 6), joint="curve")
    elif kind == "milk":
        for _ in range(40):
            x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3])
            r = rnd.uniform(8, 44)
            d.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6],
                      fill=(226, 238, 252, rnd.randint(6, 14)))

    for _ in range(1100):  # бумажная крупа поверх всей карточки
        x, y = rnd.uniform(box[0], box[2]), rnd.uniform(box[1], box[3])
        r = rnd.uniform(0.4, 1.1)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(5, 18)))

    layer = layer.filter(ImageFilter.GaussianBlur(0.4))
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), _rounded_mask(size, box, radius)))
    return Image.alpha_composite(img, layer)


def _vignette(img: Image.Image, strength: int = 120) -> Image.Image:
    dark = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dark.putalpha(ImageOps.invert(_radial_mask(img.size, 1.5))
                  .point(lambda v: int(v * strength / 255)))
    return Image.alpha_composite(img, dark)


# --------------------------------------------------------------------------
# иконки
# --------------------------------------------------------------------------
def _icon(dr: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, size: float, color):
    s = size / 2
    if kind == "nut":
        pts = [(cx + s * math.cos(math.radians(a)), cy + s * math.sin(math.radians(a)))
               for a in range(0, 360, 60)]
        dr.polygon(pts, fill=color)
        dr.ellipse([cx - s * 0.42, cy - s * 0.42, cx + s * 0.42, cy + s * 0.42],
                   fill=(255, 255, 255, 70))
        dr.ellipse([cx - s * 0.2, cy - s * 0.2, cx + s * 0.2, cy + s * 0.2], fill=color)
    elif kind == "house":
        dr.polygon([(cx, cy - s), (cx + s, cy - s * 0.1), (cx - s, cy - s * 0.1)], fill=color)
        dr.rectangle([cx - s * 0.68, cy - s * 0.08, cx + s * 0.68, cy + s], fill=color)
        dr.rectangle([cx - s * 0.2, cy + s * 0.15, cx + s * 0.2, cy + s], fill=(0, 0, 0, 0))
    elif kind == "gem":
        dr.polygon([(cx - s, cy - s * 0.55), (cx + s, cy - s * 0.55),
                    (cx + s * 0.45, cy + s * 0.75), (cx - s * 0.45, cy + s * 0.75)], fill=color)
        dr.polygon([(cx - s * 0.45, cy + s * 0.75), (cx + s * 0.45, cy + s * 0.75),
                    (cx, cy + s)], fill=_shade(color, 0.7))
        dr.polygon([(cx - s, cy - s * 0.55), (cx, cy - s), (cx, cy - s * 0.55)],
                   fill=(255, 255, 255, 100))
    elif kind == "crown":
        dr.polygon([(cx - s, cy + s * 0.6), (cx - s, cy - s * 0.75), (cx - s * 0.4, cy - s * 0.05),
                    (cx, cy - s), (cx + s * 0.4, cy - s * 0.05), (cx + s, cy - s * 0.75),
                    (cx + s, cy + s * 0.6)], fill=color)
        dr.rectangle([cx - s, cy + s * 0.6, cx + s, cy + s * 0.95], fill=_shade(color, 0.75))
    elif kind == "flame":
        dr.polygon([(cx, cy - s), (cx + s * 0.85, cy + s * 0.1), (cx + s * 0.45, cy + s),
                    (cx - s * 0.45, cy + s), (cx - s * 0.85, cy + s * 0.1)], fill=color)
        dr.polygon([(cx, cy - s * 0.25), (cx + s * 0.4, cy + s * 0.4),
                    (cx, cy + s * 0.85), (cx - s * 0.4, cy + s * 0.4)], fill=(255, 255, 255, 130))
    elif kind == "halo":
        dr.ellipse([cx - s, cy - s * 0.3, cx + s, cy + s * 0.8],
                   outline=color, width=max(2, int(s * 0.34)))
        dr.ellipse([cx - s * 0.36, cy - s, cx + s * 0.36, cy - s * 0.2], fill=color)
    elif kind == "planet":
        dr.ellipse([cx - s * 0.72, cy - s * 0.72, cx + s * 0.72, cy + s * 0.72], fill=color)
        dr.arc([cx - s, cy - s * 0.38, cx + s, cy + s * 0.38], 0, 360,
               fill=(255, 255, 255, 200), width=max(2, int(s * 0.22)))
    elif kind == "hole":
        dr.ellipse([cx - s, cy - s, cx + s, cy + s], outline=color, width=max(2, int(s * 0.3)))
        dr.ellipse([cx - s * 0.44, cy - s * 0.44, cx + s * 0.44, cy + s * 0.44], fill=color)
        dr.ellipse([cx - s * 0.15, cy - s * 0.15, cx + s * 0.15, cy + s * 0.15], fill=(0, 0, 0, 0))
    else:  # star8
        pts = []
        for i in range(16):
            r = s if i % 2 == 0 else s * 0.44
            a = math.radians(i * 22.5 - 90)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        dr.polygon(pts, fill=color)


def _fit_nick(dr, username: str | None, font, max_w: float) -> str:
    """Обрезает ник по ширине с многоточием, чтобы он не наехал на водяной знак."""
    who = "@" + (username or "player")
    while len(who) > 4 and _text_w(dr, who, font) > max_w:
        who = who[:-1]
    return who + "\u2026" if len(who) != len("@" + (username or "player")) else who


def _kettlebell(dr: ImageDraw.ImageDraw, cx: float, cy: float, s: float, color):
    """Гиря: шар на плоской пятке и кольцо-ручка сверху (нижняя половина кольца
    прячется за шаром). Трапеция читалась как сумка, дуга внутри шара — как
    шахматная пешка."""
    dark = _shade(color, 0.46)
    body_r = s * 0.58
    body_cy = cy + s * 0.12
    base_y = body_cy + body_r * 0.72

    # ручка: полное кольцо, шар перекроет его низ
    hr = s * 0.5
    hcy = body_cy - s * 0.34
    hw = max(3, int(s * 0.15))
    ring = [cx - hr, hcy - hr, cx + hr, hcy + hr]
    dr.ellipse(ring, outline=dark, width=hw + 3)
    dr.ellipse(ring, outline=color, width=hw)

    # пятка
    dr.rounded_rectangle([cx - s * 0.76, base_y - s * 0.04, cx + s * 0.76, base_y + s * 0.28],
                         radius=int(s * 0.1), fill=dark)
    # шар
    dr.ellipse([cx - body_r, body_cy - body_r, cx + body_r, body_cy + body_r], fill=dark)
    inner = body_r - max(2, int(s * 0.05))
    dr.ellipse([cx - inner, body_cy - inner, cx + inner, body_cy + inner], fill=color)
    dr.ellipse([cx - body_r * 0.68, body_cy - body_r * 0.62,
                cx - body_r * 0.24, body_cy - body_r * 0.12], fill=(255, 255, 255, 95))
    dr.rounded_rectangle([cx - s * 0.72, base_y, cx + s * 0.72, base_y + s * 0.2],
                         radius=int(s * 0.08), fill=color)
    dr.line([(cx - s * 0.72, base_y), (cx + s * 0.72, base_y)], fill=dark, width=2)


def _coin(dr: ImageDraw.ImageDraw, cx: float, cy: float, r: float, metal):
    """Маленькая аккуратная монета без буквы внутри — иначе дублирует подпись."""
    dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_shade(metal, 0.42))
    inner = r * 0.9
    steps = 8
    for i in range(steps, 0, -1):
        t = i / steps
        rr = inner * t
        k = 0.62 + 0.9 * (1 - t) ** 1.7
        dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=_shade(metal, min(1.5, k)))
    dr.ellipse([cx - inner * 0.62, cy - inner * 0.62, cx + inner * 0.62, cy + inner * 0.62],
               outline=_shade(metal, 0.7), width=max(1, int(r * 0.1)))
    dr.arc([cx - r * 0.84, cy - r * 0.84, cx + r * 0.84, cx * 0 + cy + r * 0.84], 20, 96,
           fill=(255, 255, 255, 150), width=max(1, int(r * 0.16)))
    hl = r * 0.26
    dr.ellipse([cx - r * 0.42 - hl, cy - r * 0.46 - hl * 0.6,
                cx - r * 0.42 + hl, cy - r * 0.46 + hl * 0.6], fill=(255, 255, 255, 205))


# --------------------------------------------------------------------------
# элементы карточки
# --------------------------------------------------------------------------
def _metal_frame(dr: ImageDraw.ImageDraw, box, radius: float, metal) -> None:
    """Двойная обводка с металлической фаской. Уголков нет — они читались
    как рамка выделения в редакторе."""
    dr.rounded_rectangle(box, radius=radius, outline=(255, 255, 255, 30), width=2)
    if metal is None:
        return
    dr.rounded_rectangle(box, radius=radius, outline=metal + (255,), width=5)
    dr.rounded_rectangle(_inset(box, 3.5), radius=max(4, radius - 3.5),
                         outline=_shade(metal, 1.5) + (200,), width=2)
    dr.rounded_rectangle(_inset(box, 8), radius=max(4, radius - 8),
                         outline=_shade(metal, 0.4) + (185,), width=2)


def _bevel(img: Image.Image, box, radius: float, shadow: int = 130, light: int = 70):
    """Внутренняя тень + верхняя фаска: карточка выглядит физическим объектом."""
    size = img.size
    edge = _rounded_mask(size, box, radius)
    inner = ImageOps.invert(edge.filter(ImageFilter.GaussianBlur(16)))
    sh = Image.new("RGBA", size, (0, 0, 0, 0))
    sh.putalpha(inner.point(lambda v: int(v * shadow / 255)))
    img = Image.alpha_composite(img, sh)

    span = int((box[3] - box[1]) * 0.5) + 40
    ramp_src = Image.new("L", (1, 64))
    sp = ramp_src.load()
    for i in range(64):
        sp[0, i] = int(255 * (1 - i / 63) ** 1.5)
    canvas = Image.new("L", size, 0)
    canvas.paste(ramp_src.resize((size[0], span), Image.BILINEAR), (0, int(box[1]) - 40))
    hi = Image.new("RGBA", size, (255, 255, 255, 0))
    hi.putalpha(ImageChops.multiply(edge, canvas).point(lambda v: int(v * light / 255)))
    return Image.alpha_composite(img, hi)


def _pill(img: Image.Image, cx: float, y: float, text: str, icon: str,
          pill, ink, metal) -> Image.Image:
    """Плашка редкости как металлический шильдик: градиент, внутренняя тень, тиснение."""
    h = 56
    pad_x, gap = 30, 18
    f = _font(25, "display")
    icon_size = 27
    probe = ImageDraw.Draw(img)
    width = pad_x * 2 + icon_size + gap + _text_w(probe, text.upper(), f, 3)
    x0, x1 = cx - width / 2, cx + width / 2
    radius = h / 2

    def shape(d):
        d.rounded_rectangle([x0, y, x1, y + h], radius=radius, fill=pill)

    img = _glow(img, shape, blur=13, alpha=60)

    bw, bh = int(width), h
    grad = Image.new("RGB", (bw, bh))
    gd = ImageDraw.Draw(grad)
    top_c, bot_c = _shade(pill, 1.28), _shade(pill, 0.66)
    for i in range(bh):
        t = i / (bh - 1)
        gd.line([(0, i), (bw, i)],
                fill=tuple(int(top_c[j] + (bot_c[j] - top_c[j]) * t) for j in range(3)))
    mask = _rounded_mask((bw, bh), (0, 0, bw - 1, bh - 1), radius)
    img.paste(grad, (int(x0), int(y)), mask)

    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([x0, y, x1, y + h], radius=radius,
                         outline=_shade(pill, 1.55) + (235,), width=2)
    dr.rounded_rectangle(_inset((x0, y, x1, y + h), 3.5), radius=max(3, radius - 3.5),
                         outline=_shade(pill, 0.45) + (120,), width=2)
    dr.line([(x0 + radius, y + 5), (x1 - radius, y + 5)], fill=(0, 0, 0, 60), width=3)
    if metal:
        dr.rounded_rectangle(_inset((x0, y, x1, y + h), 6), radius=max(3, radius - 6),
                             outline=metal + (110,), width=1)

    ix = x0 + pad_x + icon_size / 2
    _icon(dr, icon, ix, y + h / 2 + 1.5, icon_size, _shade(ink, 0.55))
    _icon(dr, icon, ix, y + h / 2, icon_size, ink)
    tx = x0 + pad_x + icon_size + gap
    _draw_tracked(dr, (tx, y + h / 2 - 13.5), text.upper(), f, _shade(ink, 0.6), 3)
    _draw_tracked(dr, (tx, y + h / 2 - 15.5), text.upper(), f, ink, 3)
    return img


def _avatar(img: Image.Image, avatar: Image.Image | None, username: str,
            ring, cx: float, cy: float, r: float) -> Image.Image:
    ring_w = max(3, int(r * 0.12))

    def ring_layer(d):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ring)
    img = _glow(img, ring_layer, blur=12, alpha=95)

    side = int((r - ring_w - 2) * 2)
    inner = side / 2
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, side - 1, side - 1], fill=255)
    if avatar is not None:
        img.paste(avatar.convert("RGBA").resize((side, side), Image.LANCZOS),
                  (int(cx - inner), int(cy - inner)), mask)
    else:
        plate = Image.new("RGBA", (side, side), _shade(ring, 0.45) + (255,))
        ImageDraw.Draw(plate).text((side / 2, side / 2), (username or "?")[:1].upper(),
                                   font=_font(int(inner * 1.1)), fill=(255, 255, 255, 240), anchor="mm")
        img.paste(plate, (int(cx - inner), int(cy - inner)), mask)
    return img


def _defect_stamp(img: Image.Image, cx: float, y: float, defects, max_w: float) -> Image.Image:
    """Оттиск «БРАК»: поворот −10°, полупрозрачный, с потёртостями и двоением."""
    title_f = _font(26, "display")
    text_f = _font(21)
    probe = ImageDraw.Draw(img)
    body = ", ".join(defects)
    badge_w = _text_w(probe, "БРАК", title_f, 2)
    # раскладка внутри ленты: 84 штриховка+поле, 16 зазор, справа 34 поля
    chrome = 84 + 16 + 34
    if _text_w(probe, body, text_f) > max_w - badge_w - chrome:
        while body and _text_w(probe, body + "…", text_f) > max_w - badge_w - chrome:
            body = body[:-1]
        body = (body or "—") + "…"
    band_w = min(int(max_w), int(badge_w + _text_w(probe, body, text_f) + chrome))
    band_h = 46
    pad = 26
    w_layer = band_w + pad * 2
    rnd = random.Random(f"{body}|stamp")

    def build(alpha: int, seed_shift: int = 0) -> Image.Image:
        r2 = random.Random(f"{body}|stamp|{seed_shift}")
        layer = Image.new("RGBA", (w_layer, band_h + pad * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle([pad, pad, pad + band_w, pad + band_h], radius=9,
                            fill=(214, 148, 22, alpha), outline=(96, 54, 6, alpha), width=3)
        for i in range(4):
            x = pad + 8 + i * 14
            d.line([(x, pad + band_h - 4), (x + 11, pad + 4)], fill=(58, 32, 4, alpha), width=6)
        # гранж по ленте, но ДО текста — иначе надпись не читается
        for _ in range(46):
            x, y = r2.uniform(pad, pad + band_w), r2.uniform(pad, pad + band_h)
            d.line([(x, y), (x + r2.uniform(-20, 20), y + r2.uniform(-5, 5))],
                   fill=(70, 46, 12, r2.randint(14, 34)), width=1)
        for _ in range(34):
            x, y = r2.uniform(pad, pad + band_w), r2.uniform(pad, pad + band_h)
            r = r2.uniform(1.2, 4.5)
            d.ellipse([x - r, y - r, x + r, y + r], fill=(40, 26, 8, r2.randint(14, 34)))
        cy_band = pad + band_h / 2
        d.text((pad + 86, cy_band + 2), "БРАК", font=title_f,
               fill=(118, 72, 12, alpha), anchor="lm")
        d.text((pad + 84, cy_band), "БРАК", font=title_f, fill=(48, 28, 4, alpha), anchor="lm")
        d.text((pad + 86 + _text_w(d, "БРАК", title_f, 2) + 16, cy_band), body, font=text_f,
               fill=(62, 38, 6, alpha), anchor="lm")
        return layer.rotate(-10, expand=True, resample=Image.BICUBIC)

    out = img.copy()
    ghost = build(70, 1)
    out.alpha_composite(ghost, (int(cx - ghost.width / 2 + 3), int(y + 2)))
    main = build(196, 0)
    out.alpha_composite(main, (int(cx - main.width / 2), int(y)))
    return out


# --------------------------------------------------------------------------
# геометрия
# --------------------------------------------------------------------------
def _card_plan(card, w: int, spec: dict, defects) -> dict:
    """Вся геометрия — до отрисовки. Иерархия сверху вниз:
    плашка → название → звёзды → вес → цена → подпись валюты."""
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    pad = 46

    title_lines = wrap(card.name, 19)[:2]
    title_style = spec["title"]
    title_size = 64 if title_style == "tech" else 60
    # Заголовок должен помещаться внутри безопасной зоны рамки, а не по всей ширине карточки.
    title_max_width = w - 2 * (pad + FRAME_PAD)
    while title_size > 28 and max(_text_w(probe, ln, _font(title_size, title_style), 2)
                                 for ln in title_lines) > title_max_width:
        title_size -= 2
    title_font = _font(title_size, title_style)
    line_h = int(title_size * 1.14)

    weight = int(card.weight)
    weight_font = _font(34, "serif")
    weight_txt = f"{weight:,}".replace(",", NBSP) + f"{NBSP}кг"
    bell = 48
    weight_w = bell + 18 + _text_w(probe, weight_txt, weight_font, 2)

    price_raw = f"{card.base_price:,}".replace(",", NBSP)
    price_digits = len(price_raw.replace(NBSP, ""))
    price_size = 92 if price_digits <= 7 else 80
    avail = w - pad * 2 - 60
    coin_r = 0
    while price_size > 34:
        price_font = _font(price_size, "mono")
        coin_r = price_size * 0.3
        if coin_r * 2 + COIN_GAP + _text_w(probe, price_raw, price_font, 0) <= avail:
            break
        price_size -= 3
    price_w = _text_w(probe, price_raw, price_font, 0)
    unit_font = _font(19)

    box_top = 34
    y = box_top + 22
    pill_y = y
    y += 56 + 24
    title_y = y
    y += len(title_lines) * line_h + 6
    stars_y = y
    y += 36 + 18
    weight_y = y
    y += bell + 12
    price_y = y
    price_bottom = price_y + probe.textbbox((0, 0), price_raw, font=price_font)[3]
    unit_y = price_bottom + 4

    stamp_y = None
    if defects:
        stamp_y = unit_y + 26
        y = stamp_y + 96
    else:
        y = unit_y + 22
    box_bottom = int(y + 16)

    return {
        "box": (pad, box_top, w - pad, box_bottom),
        "pill_y": pill_y, "title_y": title_y, "stars_y": stars_y,
        "weight_y": weight_y, "price_y": price_y, "price_bottom": price_bottom,
        "unit_y": unit_y, "stamp_y": stamp_y,
        "title_lines": title_lines, "title_font": title_font, "line_h": line_h,
        "weight": weight, "weight_font": weight_font, "weight_txt": weight_txt,
        "bell": bell, "weight_w": weight_w,
        "price_raw": price_raw, "price_font": price_font, "price_digits": price_digits,
        "coin_r": coin_r, "price_w": price_w, "unit_font": unit_font,
    }


def _weight_color(weight: int):
    """Одна иконка на любой вес; меняются цвет и размер, а не форма."""
    if weight >= 10000:
        return (255, 210, 118)
    if weight >= 1000:
        return (238, 226, 200)
    if weight >= 100:
        return (216, 226, 240)
    return (168, 182, 200)


def card_image(card, avatar: Image.Image | None = None, username: str | None = None) -> FSInputFile:
    """Карточка дропа: фактурный фон, двойная рамка, чёткие цифры цены
    с тенью, штамп «БРАК» и подпись внутри того же объекта."""
    spec = RARITY_VISUAL.get(card.rarity)
    if spec is None:
        try:
            from .data import RARITIES as _RAR
        except Exception:
            _RAR = {}
        spec = dict(RARITY_VISUAL["absolute"],
                    **{"name": _RAR.get(card.rarity, {}).get("name", card.rarity)})
    defects = getattr(card, "defects", None)

    w = 1000
    p = _card_plan(card, w, spec, defects)
    box = p["box"]
    footer_h = 92
    card_box = (box[0], box[1], box[2], box[3] + footer_h)
    h = int(card_box[3] + 16)
    cx = w / 2
    radius = 28
    top_c, bot_c = spec["base"]

    # --- фон: матовый градиент + текстура редкости + виньетка -------------
    img = Image.new("RGB", (w, h))
    dr = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        dr.line([(0, y), (w, y)],
                fill=tuple(int(top_c[i] + (bot_c[i] - top_c[i]) * t) for i in range(3)))
    img = _texture(img.convert("RGBA"), spec["tex"], spec["tint"],
                   f"{card.rarity}|{card.name}|{card.base_price}").convert("RGB")
    rgba = _vignette(img.convert("RGBA"), 130)

    # --- тень под карточкой (отбрасывает тень, не светится) ---------------
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow.putalpha(_rounded_mask((w, h), (card_box[0] + 4, card_box[1] + 18, card_box[2] - 4, card_box[3] + 20), radius)
                    .filter(ImageFilter.GaussianBlur(30)).point(lambda v: int(v * 195 // 255)))
    rgba = Image.alpha_composite(rgba, shadow)

    # --- стекло: полупрозрачное, сквозь него видно текстуру ---------------
    glass = Image.new("RGBA", (w, h), (6, 9, 18, 0))
    gdr = ImageDraw.Draw(glass)
    for y in range(card_box[1], card_box[3]):
        t = (y - card_box[1]) / max(1, card_box[3] - card_box[1])
        gdr.line([(card_box[0], y), (card_box[2], y)],
                 fill=(6 + int(6 * t), 9 + int(9 * t), 20 + int(16 * t), int(128 + 44 * t)))
    glass.putalpha(Image.blend(glass.getchannel("A"),
                               _rounded_mask((w, h), card_box, radius)
                               .filter(ImageFilter.GaussianBlur(22)), 0.6))
    rgba = Image.alpha_composite(rgba, glass)
    rgba = _card_grit(rgba, card_box, radius, spec, f"{card.rarity}|{card.name}")
    rgba = _bevel(rgba, card_box, radius)
    dr = ImageDraw.Draw(rgba)
    _metal_frame(dr, card_box, radius, spec["frame"])

    # --- плашка редкости ----------------------------------------------------
    rgba = _pill(rgba, cx, p["pill_y"], spec["name"], spec["icon"], spec["pill"],
                 spec["ink"], spec["frame"])
    dr = ImageDraw.Draw(rgba)

    # --- заголовок: самый крупный элемент верхнего блока, со своей тенью ---
    title_font, line_h, title_y = p["title_font"], p["line_h"], p["title_y"]
    def _title_shadow(d):
        for i, ln in enumerate(p["title_lines"]):
            _center_tracked(d, cx, title_y + i * line_h, ln, title_font, (0, 0, 0), 2)

    rgba = _drop_shadow(rgba, _title_shadow, offset=(3, 4), blur=4, alpha=190)
    dr = ImageDraw.Draw(rgba)
    for i, line in enumerate(p["title_lines"]):
        _center_tracked(dr, cx, title_y + i * line_h, line, title_font, (255, 253, 246), 2)

    # --- звёзды редкости, тесно под названием ------------------------------
    stars = "\u2605" * RARITY_STARS.get(card.rarity, 1)
    star_font = _font(36, "star")
    _center_tracked(dr, cx, p["stars_y"], stars, star_font, spec["star"], 9)

    # --- блок «вес + цена»: единый, без пустот и разделителей --------------
    weight = p["weight"]
    w_color = _weight_color(weight)
    wx = cx - p["weight_w"] / 2
    bell_cx, bell_cy = wx + p["bell"] / 2, p["weight_y"] + p["bell"] * 0.5
    rgba = _drop_shadow(rgba, lambda d: _kettlebell(
        d, bell_cx + 2, bell_cy + 3, p["bell"] * 0.5, (0, 0, 0)), offset=(0, 0), blur=3, alpha=150)
    dr = ImageDraw.Draw(rgba)
    _kettlebell(dr, bell_cx, bell_cy, p["bell"] * 0.5, w_color)
    _draw_tracked(dr, (wx + p["bell"] + 18, p["weight_y"] + 7), p["weight_txt"],
                  p["weight_font"], (226, 234, 244), 2)

    coin_r = p["coin_r"]
    px = cx - (coin_r * 2 + COIN_GAP + p["price_w"]) / 2
    price_y = p["price_y"]
    rgba = _drop_shadow(rgba, lambda d: _draw_tracked(
        d, (px + coin_r * 2 + COIN_GAP, price_y), p["price_raw"], p["price_font"], (0, 0, 0), 0),
        offset=(4, 5), blur=4, alpha=205)
    dr = ImageDraw.Draw(rgba)
    _coin(dr, px + coin_r, price_y + (p["price_bottom"] - price_y) / 2, coin_r, spec["coin"])
    _draw_tracked(dr, (px + coin_r * 2 + COIN_GAP, price_y), p["price_raw"],
                  p["price_font"], spec["price"], 0)

    # --- валюта: мелкий серый подтекст, а не часть суммы -------------------
    _draw_tracked(dr, (px + coin_r * 2 + COIN_GAP + 4, p["unit_y"]), "ФОЧЕК",
                  p["unit_font"], (168, 178, 196), 4)

    if p["stamp_y"] is not None:
        # минус 44: поворот на −10° расширяет слой, иначе лента упирается в рамку
        rgba = _defect_stamp(rgba, cx, p["stamp_y"], defects,
                              w - box[0] * 2 - FRAME_PAD * 2)

    # --- подпись внутри той же карточки ------------------------------------
    av_r = 36
    av_cy = card_box[3] - footer_h / 2
    av_cx = card_box[0] + av_r + 24
    rgba = _avatar(rgba, avatar, username or "", spec["pill"], av_cx, av_cy, av_r)
    dr = ImageDraw.Draw(rgba)
    tx = av_cx + av_r + 18
    mark_font = _font(18)
    mark = "Симулятор Жира"
    mark_w = _text_w(dr, mark, mark_font, 4)
    dr.text((tx, av_cy - 26), "Дроп выпал для", font=_font(18), fill=(206, 216, 232, 190))
    label_font = _font(21)
    who = _fit_nick(dr, username, label_font,
                       card_box[2] - FRAME_PAD - mark_w - 30 - tx)
    dr.text((tx, av_cy - 3), who, font=label_font, fill=(244, 248, 255))

    # отступ 14 от внутренней фаски рамки, иначе последние буквы ложатся на неё
    _draw_tracked(dr, (card_box[2] - FRAME_PAD - mark_w, av_cy - 9), mark,
                  mark_font, (255, 255, 255, 110), 4)

    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    rgba.convert("RGB").save(path, quality=95)
    return FSInputFile(path)


async def download_avatar(bot, user) -> Image.Image | None:
    """Аватар для карточки. Любая ошибка Telegram — не повод ронять выдачу:
    без фото рисуем заглушку с первой буквой ника."""
    if bot is None or user is None:
        return None
    cache = Path(tempfile.gettempdir()) / "zhira_avatars"
    cache.mkdir(parents=True, exist_ok=True)
    try:
        saved = await bot.download_user_profile_photo(
            user_id=user.id, destination=cache / f"{user.id}.jpg"
        )
    except Exception:
        return None
    try:
        with Image.open(saved) as im:
            return im.convert("RGB").copy()
    except Exception:
        return None


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fmt(n: int) -> str:
    return f"{n:,}"


def remaining_str(td: timedelta) -> str:
    total = max(0, int(td.total_seconds()))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} ч")
    if m:
        parts.append(f"{m} мин")
    parts.append(f"{s} сек")
    return " ".join(parts)


def photo(key: str) -> InputFile | None:
    p = ASSETS / f"{key}.jpg"
    if p.exists():
        return FSInputFile(p)
    return None


async def answer_media(message: Message, key: str, text: str, kb: InlineKeyboardMarkup | None = None):
    ph = photo(key) if key and len(text) <= 1024 else None
    if ph:
        return await message.answer_photo(ph, caption=text, reply_markup=kb, parse_mode="HTML")
    return await message.answer(text, reply_markup=kb, parse_mode="HTML")


async def edit_media(cb: CallbackQuery, key: str, text: str, kb: InlineKeyboardMarkup | None = None):
    if cb.message is None:
        return
    ph = photo(key) if key and len(text) <= 1024 else None
    has_photo = bool(getattr(cb.message, "photo", None))
    try:
        if ph and has_photo:
            await cb.message.edit_media(
                media=InputMediaPhoto(media=ph, caption=text, parse_mode="HTML"),
                reply_markup=kb,
            )
        elif not ph and not has_photo:
            await cb.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        else:
            # Telegram cannot morph a photo message into a text one (or back)
            # via edit — replace it instead.
            try:
                await cb.message.delete()
            except Exception:
                pass
            if ph:
                await cb.message.answer_photo(ph, caption=text, reply_markup=kb, parse_mode="HTML")
            else:
                await cb.message.answer(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        try:
            if ph:
                await cb.message.answer_photo(ph, caption=text, reply_markup=kb, parse_mode="HTML")
            else:
                await cb.message.answer(text, reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass
