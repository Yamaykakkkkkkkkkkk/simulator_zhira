"""Инварианты вёрстки карточки: ни один элемент не должен вылезать за рамку.

Регрессия была из-за того, что ширина текста мерилась по bbox, а рисовалась
суммой textlength по символам — водяной знак и лента «БРАК» уезжали вправо.
"""

from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from fatbot import utils as u

CARD_W = 1000
FOOTER_H = 92
PAD_SAFE = u.FRAME_PAD  # минимальный отступ от внутренней грани рамки

CASES = [
    ("common", "Кефирный животик", 18, 1_080, []),
    ("rare", "Пельменный бугорок", 74, 22_320, []),
    ("epic", "Борщевой реактор", 143, 858_000, []),
    ("legendary", "Левиафан борща", 412, 12_360_000, []),
    ("mythic", "Пельмень Судьбы", 1_250, 750_000_000, []),
    ("divine", "Борщ Хаоса", 3_100, 18_600_000_000, []),
    ("cosmic", "Пельмень Андромеды", 8_800, 704_000_000_000, ["Отёк"]),
    ("void", "Галактический Пончик", 15_400, 4_620_000_000_000, ["Пережарен"]),
    ("absolute", "Пельмень Абсолюта", 49_500, 5_940_000_000_000_000, ["Отёк", "Пережарен"]),
    # предельные случаи
    ("absolute", "ОченьДлинноеНазваниеКотороеНеВлезаетВОднуСтроку", 99_999,
     99_999_999_999_999_999, ["Отёк", "Пережарен", "Влага", "Горечь"]),
    ("common", "К", 5, 5, []),
]


def _plan(rarity, name, weight, price, defects):
    card = SimpleNamespace(rarity=rarity, name=name, weight=weight,
                           base_price=price, defects=defects)
    spec = u.RARITY_VISUAL[rarity]
    return card, u._card_plan(card, CARD_W, spec, defects)


@pytest.mark.parametrize("rarity,name,weight,price,defects", CASES,
                         ids=[c[1][:18] for c in CASES])
def test_card_elements_fit_inside_frame(rarity, name, weight, price, defects):
    card, p = _plan(rarity, name, weight, price, defects)
    box = p["box"]
    card_box = (box[0], box[1], box[2], box[3] + FOOTER_H)
    cx = CARD_W / 2
    left_limit = card_box[0] + PAD_SAFE
    right_limit = card_box[2] - PAD_SAFE

    probe = Image = None  # noqa: F841 - подсказка для читателя, draw создаётся ниже
    from PIL import Image as _Image, ImageDraw as _Draw
    probe = _Draw.Draw(_Image.new("RGB", (8, 8)))

    # 1. заголовок
    for line in p["title_lines"]:
        w = u._text_w(probe, line, p["title_font"], 2)
        assert cx - w / 2 >= left_limit, f"заголовок «{line}» шире карточки"
        assert cx + w / 2 <= right_limit

    # 2. строка цены: монета + цифры
    price_row = p["coin_r"] * 2 + u.COIN_GAP + p["price_w"]
    assert cx + price_row / 2 <= right_limit, "строка цены выходит за правый край"
    assert cx - price_row / 2 >= left_limit

    # 3. подпись валюты под цифрами
    unit_w = u._text_w(probe, "ФОЧЕК", p["unit_font"], 4)
    price_x = cx - price_row / 2 + p["coin_r"] * 2 + u.COIN_GAP
    assert price_x + unit_w <= right_limit, "подпись «ФОЧЕК» не помещается"

    # 4. блок «вес»
    assert cx + p["weight_w"] / 2 <= right_limit, "строка веса не помещается"

    # 5. лента «БРАК» (с учётом поворота на −10°)
    if p["stamp_y"] is not None:
        badge = u._text_w(probe, "БРАК", u._font(26, "display"), 2)
        body = ", ".join(card.defects)
        band_w = min(CARD_W - box[0] * 2 - u.FRAME_PAD * 2,
                     int(badge + u._text_w(probe, body, u._font(21)) + 134))
        rotated_w = band_w + 98 * 0.17  # поворот расширяет слой
        assert cx + rotated_w / 2 <= right_limit, "лента «БРАК» выходит за край"
        assert cx - rotated_w / 2 >= left_limit

    # 6. подпись: ник слева, водяной знак справа — не наезжают и не выходят
    mark_w = u._text_w(probe, "Симулятор Жира", u._font(18), 4)
    mark_x = card_box[2] - u.FRAME_PAD - mark_w
    assert mark_x + mark_w <= right_limit, "водяной знак налезает на рамку"
    assert mark_x >= left_limit
    av_cx = card_box[0] + 36 + 24
    tx = av_cx + 36 + 18
    nick = u._fit_nick(probe, "user_with_quite_a_long_name", u._font(21),
                       card_box[2] - u.FRAME_PAD - mark_w - 30 - tx)
    assert tx + u._text_w(probe, nick, u._font(21)) <= card_box[2] - u.FRAME_PAD - mark_w - 30, \
        "ник наезжает на водяной знак"


@pytest.mark.parametrize("rarity,name,weight,price,defects", CASES,
                         ids=[c[1][:18] for c in CASES])
def test_card_geometry_is_ordered_and_compact(rarity, name, weight, price, defects):
    """Порядок блоков сверху вниз и никаких огромных пустот."""
    _card, p = _plan(rarity, name, weight, price, defects)
    assert p["pill_y"] < p["title_y"] < p["stars_y"] < p["weight_y"] < p["price_y"]
    assert p["price_y"] < p["price_bottom"] < p["box"][3]
    if p["stamp_y"] is not None:
        assert p["price_bottom"] <= p["stamp_y"] < p["box"][3]
    height = p["box"][3] + FOOTER_H + 16
    assert 420 <= height <= 760, f"карточка подозрительной высоты: {height}"

@pytest.mark.parametrize("style,text", [
    ("sans", "Симулятор Жира"),
    ("display", "БОЖЕСТВЕННЫЙ"),
    ("mono", "5\u00a0940\u00a0000\u00a0000\u00a0000\u00a0000"),
    ("serif", "49\u00a0500\u00a0кг"),
    ("star", "\u2605\u2605\u2605"),
])
@pytest.mark.parametrize("tracking", [0, 4])
def test_text_width_equals_painted_width(style, text, tracking):
    """_text_w обязан совпадать с тем, что реально рисует _draw_tracked.

    Регрессия: ширина мерилась по bbox, а рисовалась суммой textlength по
    символам — трекингованные строки уезжали вправо за край карточки.
    """
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    font = u._font(28, style)
    layer = Image.new("RGBA", (1600, 140), (0, 0, 0, 0))
    u._draw_tracked(ImageDraw.Draw(layer), (20, 20), text, font, (255, 255, 255, 255), tracking)
    ink_right = layer.getbbox()[2]
    assert ink_right - 20 <= u._text_w(probe, text, font, tracking) + 1, (
        f"{style}: текст реально шире измеренного — уедет за край")
    # и наоборот: измерение не должно быть сильно больше реальности
    assert ink_right - 20 >= u._text_w(probe, text, font, tracking) - font.size // 2


def test_right_aligned_text_ends_exactly_at_anchor():
    """Правый край выровненной строки должен попадать в anchor, а не за него."""
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    anchor = 954
    text = "Симулятор Жира"
    font = u._font(18)
    tracking = 4
    layer = Image.new("RGBA", (1100, 120), (0, 0, 0, 0))
    u._draw_tracked(ImageDraw.Draw(layer), (anchor - u._text_w(probe, text, font, tracking), 20),
                    text, font, (255, 255, 255, 255), tracking)
    assert layer.getbbox()[2] <= anchor + 1, "строка вылезла за правый anchor"
