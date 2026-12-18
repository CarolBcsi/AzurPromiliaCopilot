"""
The pixel sprites of the kibo (pet.petPixelIcon) that the grids of 牧场管理 and 劳作管理 draw, for the species that make
something on the ranch (HomeRanchDrop), into assets/home/ranch/kibo/<species id>.webp (lossless, alpha kept).

The sprites come from the private extraction tool (promilia_data `export_icons` with the petPixelIcon paths as
targets), an icons.json + icons/ folder like the other icon exports:

    python -m dev_tools.ranch_sprites <export folder with icons.json>
"""
import argparse
import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.getcwd())
import module  # noqa: E402,F401
from tasks.home.keywords import HomeRanchDrop  # noqa: E402

OUT = 'assets/home/ranch/kibo'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder')
    args = parser.parse_args()
    species = sorted({s for drop in HomeRanchDrop.instances.values() for s in drop.species})
    records = {}
    with open(os.path.join(args.folder, 'icons.json'), encoding='utf-8') as f:
        for record in json.load(f):
            if record.get('status') != 'exported':
                continue
            for key in record['keys']:
                table, _, ident = key.partition(':')
                if table == 'pet' and ident.isdigit():
                    records[int(ident)] = record
    os.makedirs(OUT, exist_ok=True)
    missing = []
    for ident in species:
        record = records.get(ident)
        if record is None:
            missing.append(ident)
            continue
        with Image.open(os.path.join(args.folder, record['file'])) as image:
            image.convert('RGBA').save(f'{OUT}/{ident}.webp', format='WEBP', lossless=True, exact=True)
    print(f'{len(species) - len(missing)} sprites written to {OUT}, missing {missing}')


if __name__ == '__main__':
    main()
