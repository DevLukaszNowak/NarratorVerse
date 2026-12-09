#!/usr/bin/env python3
"""Resize the supplied artwork for the app and hicolor icon theme."""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/io.github.DevVoidPL.NarratorVerse.png'
SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
FULL_BLEED = (16, 24, 32)
FOOTPRINT = 104 / 128
OPAQUE, CLEAR = 200, 24


def clean_alpha(value):
    if value >= OPAQUE: return 255
    if value <= CLEAR: return 0
    return round((value - CLEAR) * 255 / (OPAQUE - CLEAR))


def artwork():
    with Image.open(SOURCE) as source:
        image = source.convert('RGBA')
    size = max(image.size)
    canvas = Image.new('RGBA', (size, size))
    canvas.paste(image, ((size - image.width) // 2, (size - image.height) // 2))
    alpha = canvas.getchannel('A').point(clean_alpha)
    canvas.putalpha(alpha)
    empty = Image.new('RGBA', canvas.size)
    return Image.composite(canvas, empty, alpha.point(lambda value: 255 if value else 0))


def render(canvas, size):
    if size in FULL_BLEED:
        small = canvas.resize((size, size), Image.Resampling.LANCZOS)
        small.putalpha(small.getchannel('A').point(lambda value: 0 if value < 16 else value))
        return small
    inner = round(size * FOOTPRINT)
    result = Image.new('RGBA', (size, size))
    offset = (size - inner) // 2
    result.paste(canvas.resize((inner, inner), Image.Resampling.LANCZOS), (offset, offset))
    return result


def generate():
    canvas = artwork()
    folder = ROOT / 'data/icons'
    canvas.save(folder / 'artwork.png')
    for size in SIZES:
        render(canvas, size).save(folder / f'{size}x{size}.png', optimize=True)
    for name, size in (('32x32.png', 32), ('128x128.png', 128), ('128x128@2x.png', 256), ('icon.png', 512)):
        render(canvas, size).save(ROOT / 'src-tauri/icons' / name, optimize=True)


if __name__ == '__main__':
    generate()
