"""Превью карточек дропа: генерирует все редкости + контактный лист.

Запуск:  python scripts/preview_cards.py
Результат: preview/card_<редкость>.png и preview/cards_sheet.png
"""

import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fatbot.data import RARITIES  # noqa: E402
from fatbot.utils import card_image  # noqa: E402

OUT = ROOT / "preview"

# правдоподобные примеры: реальные имена предметов + крайние значения веса/цены,
# чтобы проверить вёрстку и на самых коротких, и на самых длинных числах
SAMPLES = {
    "common": ("Кефирный животик", 18, 1_080, []),
    "rare": ("Пельменный бугорок", 74, 22_320, []),
    "epic": ("Борщевой реактор", 143, 858_000, []),
    "legendary": ("Левиафан борща", 412, 12_360_000, []),
    "mythic": ("Пельмень Судьбы", 1_250, 750_000_000, []),
    "divine": ("Борщ Хаоса", 3_100, 18_600_000_000, []),
    "cosmic": ("Пельмень Андромеды", 8_800, 704_000_000_000, ["Отёк"]),
    "void": ("Галактический Пончик", 15_400, 4_620_000_000_000, ["Пережарен"]),
    "absolute": ("Пельмень Абсолюта", 49_500, 5_940_000_000_000_000, ["Отёк", "Пережарен"]),
}


def fake_avatar() -> Image.Image:
    """Заглушка вместо аватара игрока: тёмный круг + «толстяк»."""
    av = Image.new("RGB", (200, 200), (34, 46, 74))
    d = ImageDraw.Draw(av)
    d.ellipse([62, 26, 138, 110], fill=(232, 186, 142))
    d.ellipse([24, 96, 176, 230], fill=(58, 92, 150))
    return av


def main() -> None:
    OUT.mkdir(exist_ok=True)
    avatar = fake_avatar()
    sheets = []

    for rarity, (name, weight, price, defects) in SAMPLES.items():
        card = SimpleNamespace(rarity=rarity, name=name, weight=weight,
                               base_price=price, defects=defects)
        shot = card_image(card, avatar=avatar, username="frssme")
        dest = OUT / f"card_{rarity}.png"
        shutil.copy(shot.path, dest)
        print(f"{rarity:9} {RARITIES[rarity]['name']:13} {name} — {dest}")

        im = Image.open(dest).convert("RGB")
        scale = 620 / im.width
        sheets.append(im.resize((620, int(im.height * scale)), Image.LANCZOS))

    cols = 3
    rows = (len(sheets) + cols - 1) // cols
    pad, label_h = 18, 34
    cell_w = 620
    cell_h = max(im.height for im in sheets) + label_h
    sheet = Image.new("RGB", (cols * cell_w + (cols + 1) * pad,
                              rows * cell_h + (rows + 1) * pad), (18, 20, 26))
    d = ImageDraw.Draw(sheet)
    font = _label_font()
    for i, im in enumerate(sheets):
        r, c = divmod(i, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + pad)
        d.text((x, y), RARITIES[list(SAMPLES)[i]]["name"].upper(), font=font, fill=(150, 160, 180))
        sheet.paste(im, (x, y + label_h))
    sheet.save(OUT / "cards_sheet.png", quality=95)
    print("\nконтактный лист:", OUT / "cards_sheet.png")


def _label_font():
    from PIL import ImageFont
    for p in (ROOT / "assets" / "DejaVuSans-Bold.ttf",):
        if p.exists():
            return ImageFont.truetype(str(p), 22)
    return ImageFont.load_default()


if __name__ == "__main__":
    main()