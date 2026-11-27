#!/usr/bin/env python3
"""Landscape 490×192 quota face, using the TIME FLIES split: clock left, data cards right."""

from PIL import Image, ImageDraw, ImageFont

WIDTH = 490
HEIGHT = 192
SCALE = 2
TRACK = (36, 36, 36, 255)
CARDS = [
    {"title": "Claude Code", "color": (232, 132, 60, 255), "rows": (("5H", 36), ("7D", 22)), "origin": (186, 12)},
    {"title": "Codex S", "color": (61, 220, 151, 255), "rows": (("5H", 62), ("7D", 41)), "origin": (332, 12)},
    {"title": "Codex C", "color": (47, 191, 138, 255), "rows": (("5H", 18), ("7D", 55)), "origin": (186, 100)},
    {"title": "Cursor", "color": (108, 140, 255, 255), "rows": (("5H", None), ("7D", 15)), "origin": (332, 100)},
]


def font(size, bold=False):
    path = "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf"
    return ImageFont.truetype(path, size * SCALE)


def cjk(size):
    return ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size * SCALE, index=0)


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


def meter(draw, origin, used, color):
    x, y = origin
    width = 62
    height = 6
    rounded(draw, (x, y, x + width, y + height), 3, fill=TRACK)
    if used is None:
        return
    filled = max(2, round(width * used / 100)) if used else 0
    if filled:
        rounded(draw, (x, y, x + filled, y + height), 3, fill=color)


def card(draw, spec):
    x, y = spec["origin"]
    width, height = 142, 80
    rounded(draw, (x, y, x + width, y + height), 10, fill=(16, 16, 16, 255), outline=(42, 42, 42, 255))
    text(draw, spec["title"], (x + 12, y + 16), font(13, True), spec["color"], "lm")
    for index, (label, used) in enumerate(spec["rows"]):
        row = y + 38 + index * 20
        text(draw, label, (x + 12, row), font(11), (138, 138, 138, 255), "lm")
        meter(draw, (x + 40, row - 3), used, spec["color"])
        text(draw, "--" if used is None else f"{used}%", (x + width - 12, row), font(12, True), (255, 255, 255, 255), "rm")


def main():
    image = Image.new("RGBA", (WIDTH * SCALE, HEIGHT * SCALE), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    draw.line([176 * SCALE, 16 * SCALE, 176 * SCALE, 176 * SCALE], fill=(42, 42, 42, 255), width=SCALE)
    text(draw, "21:08", (94, 58), font(38, True), (255, 255, 255, 255))
    text(draw, "11月17日  周二", (94, 98), cjk(13), (138, 138, 138, 255))
    text(draw, "DS", (94, 128), cjk(12), (138, 138, 138, 255))
    text(draw, "¥86.20", (94, 154), font(20, True), (255, 255, 255, 255))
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
