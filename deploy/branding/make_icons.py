"""
Render the APC icon set with Pillow, no external assets.

    python deploy/branding/make_icons.py [--out deploy/branding/icons]

Output (committed, re-run after changing the design):
    icon.png            1024x1024  electron-builder app icon (mac .icns / linux)
    icon.ico            16..256    electron-builder windows exe icon
    icon-512.png        512x512    preview / docs
    favicon.png         64x64      frontend browser tab icon
    tray/icon.png       32x32      linux tray, 1x
    tray/icon@2x.png    64x64      linux tray, 2x
    tray/icon.ico       16..64     windows tray
    tray/icon-mac.png   18x18      macOS menu bar, 1x
    tray/icon-mac@2x.png 36x36     macOS menu bar, 2x

Design: rounded square with an indigo -> teal gradient, a white geometric "A"
(chevron + crossbar) and a small gold four-point sparkle. The tray variants drop
the sparkle and thicken the strokes so the glyph stays readable at 16 px.
"""
import argparse
import os

from PIL import Image, ImageDraw

TOP = (30, 58, 138)       # indigo-900
BOTTOM = (13, 148, 136)   # teal-600
WHITE = (255, 255, 255, 255)
GOLD = (251, 191, 36, 255)

SS = 4  # supersampling factor


def _gradient(size):
    grad = Image.new('RGBA', (1, size))
    for y in range(size):
        t = y / max(size - 1, 1)
        grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)) + (255,))
    return grad.resize((size, size))


def _glyph(draw, s, stroke, with_bar=True):
    """
    Draw the "A" on a canvas of size s. Coordinates are fractions of s.
    """
    apex = (0.5 * s, 0.20 * s)
    left = (0.22 * s, 0.80 * s)
    right = (0.78 * s, 0.80 * s)
    w = int(stroke * s)
    draw.line([left, apex, right], fill=WHITE, width=w, joint='curve')
    # round caps
    r = w / 2
    for x, y in (left, right, apex):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=WHITE)
    if with_bar:
        y = 0.60 * s
        # crossbar spans between the two legs at height y
        t = (y - apex[1]) / (left[1] - apex[1])
        x1 = apex[0] + (left[0] - apex[0]) * t
        x2 = apex[0] + (right[0] - apex[0]) * t
        bw = int(stroke * 0.8 * s)
        draw.line([(x1, y), (x2, y)], fill=WHITE, width=bw)


def _sparkle(draw, cx, cy, r):
    k = r * 0.28
    pts = [(cx, cy - r), (cx + k, cy - k), (cx + r, cy), (cx + k, cy + k),
           (cx, cy + r), (cx - k, cy + k), (cx - r, cy), (cx - k, cy - k)]
    draw.polygon(pts, fill=GOLD)


def render(size, tray=False):
    s = size * SS
    bg = _gradient(s)
    mask = Image.new('L', (s, s), 0)
    radius = int(s * (0.18 if tray else 0.22))
    inset = 0 if tray else int(s * 0.04)
    ImageDraw.Draw(mask).rounded_rectangle([inset, inset, s - inset - 1, s - inset - 1], radius=radius, fill=255)
    img = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    img.paste(bg, (0, 0), mask)
    draw = ImageDraw.Draw(img)
    if tray:
        _glyph(draw, s, stroke=0.15, with_bar=size >= 24)
    else:
        _glyph(draw, s, stroke=0.11)
        _sparkle(draw, 0.76 * s, 0.26 * s, 0.10 * s)
    return img.resize((size, size), Image.LANCZOS)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=os.path.join(here, 'icons'))
    args = parser.parse_args()
    out = args.out
    os.makedirs(os.path.join(out, 'tray'), exist_ok=True)

    big = render(1024)
    big.save(os.path.join(out, 'icon.png'))
    render(512).save(os.path.join(out, 'icon-512.png'))
    render(64).save(os.path.join(out, 'favicon.png'))
    ico_sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    render(256).save(os.path.join(out, 'icon.ico'), sizes=[(x, x) for x in ico_sizes],
                     append_images=[render(x) for x in ico_sizes[:-1]])

    render(32, tray=True).save(os.path.join(out, 'tray', 'icon.png'))
    render(64, tray=True).save(os.path.join(out, 'tray', 'icon@2x.png'))
    render(18, tray=True).save(os.path.join(out, 'tray', 'icon-mac.png'))
    render(36, tray=True).save(os.path.join(out, 'tray', 'icon-mac@2x.png'))
    tray_sizes = [16, 20, 24, 32, 40, 48, 64]
    render(64, tray=True).save(os.path.join(out, 'tray', 'icon.ico'), sizes=[(x, x) for x in tray_sizes],
                               append_images=[render(x, tray=True) for x in tray_sizes[:-1]])
    print(f'Icons written to {out}')


if __name__ == '__main__':
    main()
