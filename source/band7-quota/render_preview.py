#!/usr/bin/env python3
"""Landscape 490×192 quota face preview (2× HiDPI), matching build_face.py large-number typography."""

from PIL import Image, ImageDraw, ImageFont

WIDTH = 490
HEIGHT = 192
SCALE = 2
TRACK = (30, 30, 30, 255)
CARD_W = 153
CARD_H = 90
CARDS = [
    {"title": "Claude Code", "color": (232, 132, 60, 255), "rows": (("5H", 64), ("7D", 78)), "origin": (166, 4)},
    {"title": "Codex S", "color": (61, 220, 151, 255), "rows": (("5H", 38), ("7D", 59)), "origin": (323, 4)},
    {"title": "Codex C", "color": (47, 191, 138, 255), "rows": (("5H", 82), ("7D", 45)), "origin": (166, 98)},
    {"title": "AG Gemini", "color": (108, 140, 255, 255), "rows": (("5H", 75), ("7D", 90)), "origin": (323, 98)},
]


def font(size, bold=False):
    path = "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf"
    return ImageFont.truetype(path, size * SCALE)


def cjk(size, bold=False):
    return ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size * SCALE, index=2 if bold else 0)


def text(draw, value, point, face, fill, align="mm"):
    draw.text((point[0] * SCALE, point[1] * SCALE), value, font=face, fill=fill, anchor=align)


def rounded(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(
        [value * SCALE for value in box],
        radius=radius * SCALE,
        fill=fill,
        outline=outline,
        width=width * SCALE,
    )


def meter(draw, origin, value, color):
    x, y = origin
    width = 42
    height = 8
    rounded(draw, (x, y, x + width, y + height), 4, fill=TRACK)
    if value is None:
        return
    filled = max(2, round(width * value / 100)) if value else 0
    if filled:
        rounded(draw, (x, y, x + filled, y + height), 4, fill=color)


def card(draw, spec):
    x, y = spec["origin"]
    rounded(draw, (x, y, x + CARD_W, y + CARD_H), 10, fill=(0, 0, 0, 255), outline=(40, 40, 40, 255))
    text(draw, spec["title"], (x + 8, y + 16), font(18, True), spec["color"], "lm")
    for index, (label, value) in enumerate(spec["rows"]):
        row = y + 43 + index * 28
        text(draw, label, (x + 8, row), font(15, True), (145, 145, 145, 255), "lm")
        meter(draw, (x + 31, row - 4), value, spec["color"])
        text(draw, "--" if value is None else f"{value}%", (x + CARD_W - 7, row), font(25, True), (200, 200, 200, 255), "rm")


def main():
    image = Image.new("RGBA", (WIDTH * SCALE, HEIGHT * SCALE), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    draw.line([160 * SCALE, 14 * SCALE, 160 * SCALE, 178 * SCALE], fill=(40, 40, 40, 255), width=SCALE)
    rounded(draw, (60, 12, 83, 23), 3, fill=(0, 0, 0, 255), outline=(145, 145, 145, 255), width=1)
    draw.rectangle([84 * SCALE, 15 * SCALE, 85 * SCALE + (SCALE - 1), 20 * SCALE + (SCALE - 1)], fill=(145, 145, 145, 255))
    bat_value = 82
    bat_fill = max(1, round(20 * bat_value / 100))
    bat_color = (232, 90, 90, 255) if bat_value <= 20 else (61, 220, 151, 255)
    draw.rectangle([62 * SCALE, 14 * SCALE, (62 + bat_fill) * SCALE - 1, 22 * SCALE - 1], fill=bat_color)
    text(draw, f"{bat_value}%", (91, 18), font(16, True), (200, 200, 200, 255), "lm")
    text(draw, "21:08", (86, 52), font(54, True), (200, 200, 200, 255))
    text(draw, "11月17日 周二", (84, 96), cjk(18, True), (145, 145, 145, 255))
    text(draw, "DeepSeek", (84, 123), font(18, True), (77, 150, 255, 255))
    text(draw, "¥86.20", (84, 156), font(36, True), (200, 200, 200, 255))
    for spec in CARDS:
        card(draw, spec)

    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, image.width - 1, image.height - 1], radius=28 * SCALE, fill=255)
    image.putalpha(mask)
    plate = Image.new("RGBA", (image.width + 48, image.height + 48), (18, 18, 18, 255))
    plate.paste(image, (24, 24), image)
    plate.save("/Users/sep/Developer/miband-watchfaces/source/band7-quota/preview.png")


if __name__ == "__main__":
    main()
