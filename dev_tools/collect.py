"""
Put a screenshot into the collection of the golden tests.

    python -m dev_tools.collect /path/to/capture.png login/title
    python -m dev_tools.collect capture.png combat/battle_auto --mask 20,280,245,306

The screenshot is saved as lossless webp at collection/<name>.webp with the UID
at the bottom left blacked out, plus every --mask area (player names and the like).
Original captures stay outside of the repository, the collection is what tests
and bug reports may show.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# "UID:xxxxxxxxxxx" at the bottom left of every page
UID_AREA = (100, 694, 240, 720)
SCREEN_SIZE = (1280, 720)


def parse_area(text):
    values = [int(v) for v in text.replace(' ', '').split(',')]
    if len(values) != 4:
        raise argparse.ArgumentTypeError(f'Area must be x1,y1,x2,y2: {text}')
    return tuple(values)


def collect(source, name, masks=(), force=False):
    from alasio.base.image.imfile import image_load, image_save, image_size

    image = image_load(source)
    if image_size(image) != SCREEN_SIZE:
        raise ValueError(f'Screenshot must be 1280x720, got {image_size(image)}: {source}')
    image = image.copy()
    for x1, y1, x2, y2 in (UID_AREA, *masks):
        image[y1:y2, x1:x2] = 0

    name = name.replace('\\', '/').strip('/')
    if name.endswith('.webp'):
        name = name[:-5]
    file = os.path.join(ROOT, 'collection', f'{name}.webp')
    if os.path.exists(file) and not force:
        raise FileExistsError(f'{file} exists, use --force to replace it')
    os.makedirs(os.path.dirname(file), exist_ok=True)
    image_save(file, image)
    return file


def main():
    parser = argparse.ArgumentParser(prog='python -m dev_tools.collect')
    parser.add_argument('source', help='screenshot file, 1280x720')
    parser.add_argument('name', help='path under collection/ without extension, e.g. login/title')
    parser.add_argument('--mask', type=parse_area, action='append', default=[],
                        help='extra area to black out, x1,y1,x2,y2, repeatable')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, ROOT)
    print(collect(args.source, args.name, masks=args.mask, force=args.force))


if __name__ == '__main__':
    main()
