"""
Look at parts of screenshots closely, to pick the area of an asset.

    python -m dev_tools.crop sheet out.png shot.png:560,540,720,572 shot2.png:0,0,200,100 --scale 3
    python -m dev_tools.crop grid out.png shot.png --step 100

`sheet` puts every crop on one image, enlarged, each labelled with its area.
`grid` draws a coordinate grid over a screenshot.
`bbox` prints the bounding box of the bright pixels inside rough areas.
"""
import argparse
import os

import cv2
import numpy as np


def load(path):
    image = cv2.imread(path, cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(path)
    return image


def cmd_sheet(args):
    tiles = []
    for item in args.items:
        path, _, area = item.rpartition(':')
        x1, y1, x2, y2 = (int(v) for v in area.split(','))
        image = load(path)[y1:y2, x1:x2]
        image = cv2.resize(image, None, fx=args.scale, fy=args.scale, interpolation=cv2.INTER_NEAREST)
        label = f'{os.path.basename(path)[:28]} {x1},{y1},{x2},{y2}'
        height, width = image.shape[:2]
        canvas = np.full((height + 22, max(width, 9 * len(label)), 3), 40, dtype=np.uint8)
        canvas[22:22 + height, :width] = image
        cv2.putText(canvas, label, (2, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(canvas)
    # stack tiles in rows no wider than --width
    rows, row, row_width = [], [], 0
    for tile in tiles:
        if row and row_width + tile.shape[1] > args.width:
            rows.append(row)
            row, row_width = [], 0
        row.append(tile)
        row_width += tile.shape[1] + 6
    if row:
        rows.append(row)
    lines = []
    for row in rows:
        height = max(t.shape[0] for t in row)
        parts = []
        for tile in row:
            pad = np.full((height, tile.shape[1] + 6, 3), 0, dtype=np.uint8)
            pad[:tile.shape[0], :tile.shape[1]] = tile
            parts.append(pad)
        lines.append(np.hstack(parts))
    width = max(line.shape[1] for line in lines)
    out = np.vstack([np.pad(line, ((0, 6), (0, width - line.shape[1]), (0, 0))) for line in lines])
    cv2.imwrite(args.out, out)
    print(args.out, out.shape[1], out.shape[0])


def cmd_grid(args):
    image = load(args.image)
    if args.area:
        x1, y1, x2, y2 = (int(v) for v in args.area.split(','))
    else:
        x1, y1, x2, y2 = 0, 0, image.shape[1], image.shape[0]
    step = args.step
    for x in range((x1 // step + 1) * step, x2, step):
        cv2.line(image, (x, y1), (x, y2), (0, 255, 255), 1)
        cv2.putText(image, str(x), (x + 2, y1 + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1, cv2.LINE_AA)
    for y in range((y1 // step + 1) * step, y2, step):
        cv2.line(image, (x1, y), (x2, y), (0, 255, 255), 1)
        cv2.putText(image, str(y), (x1 + 2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1, cv2.LINE_AA)
    image = image[y1:y2, x1:x2]
    if args.scale != 1:
        image = cv2.resize(image, None, fx=args.scale, fy=args.scale, interpolation=cv2.INTER_NEAREST)
    cv2.imwrite(args.out, image)
    print(args.out, image.shape[1], image.shape[0])


def cmd_bbox(args):
    """
    Print the bounding box of the bright (or dark) pixels inside rough areas,
    so an asset area can be cut tight around a glyph
    """
    for item in args.items:
        path, _, area = item.rpartition(':')
        x1, y1, x2, y2 = (int(v) for v in area.split(','))
        image = load(path)[y1:y2, x1:x2]
        value = image.min(axis=2) if not args.dark else 255 - image.max(axis=2)
        ys, xs = np.where(value >= args.thr)
        if not len(xs):
            print(f'{os.path.basename(path)[:24]} {area}: nothing over {args.thr}')
            continue
        box = (x1 + int(xs.min()), y1 + int(ys.min()), x1 + int(xs.max()) + 1, y1 + int(ys.max()) + 1)
        print(f'{os.path.basename(path)[:24]} {area}: bbox={box[0]},{box[1]},{box[2]},{box[3]} '
              f'size={box[2] - box[0]}x{box[3] - box[1]} pixels={len(xs)}')


def main():
    parser = argparse.ArgumentParser(prog='python -m dev_tools.crop')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('sheet')
    p.add_argument('out')
    p.add_argument('items', nargs='+', help='image.png:x1,y1,x2,y2')
    p.add_argument('--scale', type=float, default=3)
    p.add_argument('--width', type=int, default=1500)
    p.set_defaults(func=cmd_sheet)
    p = sub.add_parser('bbox')
    p.add_argument('items', nargs='+', help='image.png:x1,y1,x2,y2')
    p.add_argument('--thr', type=int, default=200)
    p.add_argument('--dark', action='store_true', help='box of dark pixels instead of bright ones')
    p.set_defaults(func=cmd_bbox)
    p = sub.add_parser('grid')
    p.add_argument('out')
    p.add_argument('image')
    p.add_argument('--step', type=int, default=100)
    p.add_argument('--area', help='x1,y1,x2,y2 to show only a part')
    p.add_argument('--scale', type=float, default=1)
    p.set_defaults(func=cmd_grid)
    args = parser.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
