"""Rebuild the local app identity assets with the existing Pillow dependency."""
from pathlib import Path

from PIL import Image, ImageDraw


def build(size):
    image = Image.new("RGB", (512, 512), "#157353")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((123, 116, 389, 396), radius=24, fill="#f5f7f6")
    draw.rounded_rectangle((181, 90, 331, 148), radius=18, fill="#d3a83c")
    for y in (190, 258, 326):
        draw.rounded_rectangle((155, y, 191, y + 34), radius=6, fill="#157353")
        draw.line((165, y + 17, 172, y + 23, 183, y + 10), fill="#ffffff", width=5)
        draw.rounded_rectangle((216, y + 11, 350, y + 23), radius=5, fill="#526b5f")
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    for size, name in ((192, "icon-192.png"), (512, "icon-512.png"), (180, "apple-touch-icon.png")):
        build(size).save(root / name, optimize=True)
