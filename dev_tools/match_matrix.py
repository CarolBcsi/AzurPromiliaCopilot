"""
Match assets against many screenshots at once, to see where an asset appears
and, more important, where it must not.

    python -m dev_tools.match_matrix assets/base/page --images collection
    python -m dev_tools.match_matrix assets/login assets/base --images /path/to/captures --list names.txt
    python -m dev_tools.match_matrix --all --images collection --min 0.6

Prints one line per asset: the screenshots it matched, and the best near misses.
`--images` takes folders (searched recursively for png / webp) or files.
`--list` is a text file of `name<TAB>path` rows, the name is what gets printed.
"""
import argparse
import importlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def iter_images(paths, list_file=None):
    if list_file:
        with open(list_file, encoding='utf-8') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line or line.startswith('#'):
                    continue
                name, _, path = line.partition('\t')
                yield name, path or name
    for path in paths:
        if os.path.isdir(path):
            for folder, _, files in sorted(os.walk(path)):
                for file in sorted(files):
                    if file.startswith('~'):
                        continue
                    if file.lower().endswith(('.png', '.webp')):
                        full = os.path.join(folder, file)
                        yield os.path.relpath(full, path), full
        elif os.path.isfile(path):
            yield os.path.basename(path), path


def iter_asset_folders(folders, everything=False):
    if everything:
        for folder, _, files in sorted(os.walk(os.path.join(ROOT, 'assets'))):
            if 'asset.py' in files:
                yield os.path.relpath(folder, ROOT).replace(os.sep, '/')
        return
    for folder in folders:
        folder = folder.strip('/').replace('\\', '/')
        full = os.path.join(ROOT, folder)
        for sub, _, files in sorted(os.walk(full)):
            if 'asset.py' in files:
                yield os.path.relpath(sub, ROOT).replace(os.sep, '/')


def main():
    parser = argparse.ArgumentParser(prog='python -m dev_tools.match_matrix')
    parser.add_argument('folders', nargs='*', help='asset folders, e.g. assets/base/page')
    parser.add_argument('--all', action='store_true', help='every asset folder')
    parser.add_argument('--images', nargs='*', default=[], help='screenshot folders or files')
    parser.add_argument('--list', help='text file of name<TAB>path rows')
    parser.add_argument('--min', type=float, default=0.7, help='show near misses above this similarity')
    parser.add_argument('--only', help='only assets whose name contains this text')
    args = parser.parse_args()

    from alasio.assets.template import Asset
    from alasio.base.image.imfile import image_load

    from module.base.button import get_button

    # One screenshot in memory at a time: every asset is matched against it, then it is dropped (keeping all of
    # them took 10 GB over the private captures and the host ran out of memory)
    buttons = []
    for folder in iter_asset_folders(args.folders, everything=args.all):
        module = importlib.import_module(folder.replace('/', '.') + '.asset')
        for name, asset in sorted(vars(module).items()):
            if not isinstance(asset, Asset):
                continue
            if args.only and args.only not in name:
                continue
            buttons.append((folder, name, get_button(asset), [], []))

    count = 0
    for image_name, path in iter_images(args.images, args.list):
        try:
            image = image_load(path)
        except Exception as e:
            print(f'skip {path}: {e}')
            continue
        if image.shape[:2] != (720, 1280):
            continue
        count += 1
        for _, _, button, matched, near in buttons:
            result = button.match(image)
            if result:
                matched.append(f'{image_name}({result.similarity:.2f})')
            elif result.similarity >= args.min:
                near.append(f'{image_name}({result.similarity:.2f},c{result.colordiff:.0f})')
    print(f'{count} screenshots')

    for folder, name, button, matched, near in buttons:
        print(f'\n{folder}/{name}  method={button.templates[0].method}')
        print(f'  match {len(matched)}: ' + ' '.join(matched))
        if near:
            print(f'  near  {len(near)}: ' + ' '.join(near))

if __name__ == '__main__':
    main()
