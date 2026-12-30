"""
Command line of the asset folders, the same files the asset manager of the web
UI edits (assets/<folder>/asset.py, resource.json, ~resource.webp, TEMPLATE.webp).

    python -m dev_tools.asset add assets/login LOGIN_START --source shot.png --area 560,540,720,572
    python -m dev_tools.asset add assets/login LOGIN_START --source shot2.png --area 560,540,720,572 --append
    python -m dev_tools.asset batch spec.yaml
    python -m dev_tools.asset list assets/login
    python -m dev_tools.asset del assets/login LOGIN_START
    python -m dev_tools.asset match assets/login LOGIN_START image.png

A source screenshot is copied into the asset folder as a "~name.webp" resource.
Resources are full screenshots of a real account, they are tracked in
resource.json but never committed (see .gitignore).

batch spec, a list of assets:
    - folder: assets/login
      name: LOGIN_START
      source: /path/to/shot.png
      area: [560, 540, 720, 572]
      # optional
      search: [540, 520, 740, 592]
      button: [500, 530, 780, 580]
      similarity: 0.8
      colordiff: 40
      match: match_template          # or match_color, match_template_luma ...
      interval: 3
      doc: The start button of the title page
      append: false                  # true to add one more template (frame) to an existing asset
"""
import argparse
import os
import sys

import yaml

from alasio.ext.env import set_project_root

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
set_project_root(os.path.join(ROOT, 'gui.py'), up=1)

from alasio.assets.model.folder import AssetFolder as AlasioAssetFolder  # noqa: E402
from alasio.assets.model.parser import MetaAsset, MetaTemplate  # noqa: E402
from alasio.base.image.color import get_color  # noqa: E402
from alasio.base.image.imfile import crop, image_load  # noqa: E402
from alasio.base.op import RGB, Area  # noqa: E402
from alasio.config.entry.mod_entry import ModEntry  # noqa: E402
from alasio.ext.path.atomic import atomic_read_bytes  # noqa: E402
from alasio.logger import logger  # noqa: E402

MATCH_METHODS = ('match_template', 'match_color', 'match_template_color',
                 'match_template_luma', 'match_template_luma_color', 'match_template_white',
                 'match_template_glyph', 'match_template_luma_glyph')


class AssetFolder(AlasioAssetFolder):
    def _template_codegen(self, gen, template):
        # Alasio emits a raw area/color line with no comma before per-template overrides.
        overrides = ('search', 'button', 'match', 'similarity', 'colordiff')
        if all(getattr(template, key) is None for key in overrides):
            return super()._template_codegen(gen, template)
        args = []
        if template.lang:
            args.append(f'lang={template.lang!r}')
        if template.frame != 1:
            args.append(f'frame={template.frame!r}')
        for key in ('area', 'search', 'color', 'button', 'match', 'similarity', 'colordiff'):
            value = getattr(template, key)
            if value is not None:
                args.append(f'{key}={value if key == "match" else repr(value)}')
        with gen.Object(cls='Template'):
            gen.Raw(', '.join(args))
            if template.source:
                gen.Comment(f'source={template.source!r}')


def get_folder(path):
    path = path.strip('/').replace('\\', '/')
    if not path.startswith('assets/'):
        path = f'assets/{path}'
    entry = ModEntry(ROOT)
    return AssetFolder(entry, path)


def parse_area(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = [int(v) for v in value.replace(' ', '').split(',')]
    if len(value) != 4:
        raise ValueError(f'Area must have 4 values: {value}')
    x1, y1, x2, y2 = (int(v) for v in value)
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f'Area is empty: {value}')
    return Area((x1, y1, x2, y2))


def ensure_resource(folder: AssetFolder, source):
    """
    Copy a screenshot into the asset folder as a tracked resource

    Returns:
        str: Resource name, e.g. "~login_title.webp"
    """
    stem = os.path.splitext(os.path.basename(source))[0].lstrip('~')
    name = f'~{stem}.webp'
    if name in folder.resources and (folder.folder / name).exists():
        return name
    data = atomic_read_bytes(source)
    return folder.resource_add_bytes(source, data, track=True)


def add_asset(folder_path, name, source, area, search=None, button=None, similarity=None, colordiff=None,
              match=None, interval=None, doc='', append=False, lang=''):
    folder = get_folder(folder_path)
    os.makedirs(folder.folder, exist_ok=True)
    area = parse_area(area)
    resource = ensure_resource(folder, source)
    image = image_load(folder.folder / resource)
    color = RGB(get_color(crop(image, area, copy=False))).as_uint8()

    if match is not None:
        match = match.split('.')[-1]
        if match not in MATCH_METHODS:
            raise ValueError(f'Unknown match method "{match}", expect one of {MATCH_METHODS}')
        match = f'Template.{match}'

    assets = folder.assets
    template = MetaTemplate(area=area, color=color, source=resource, lang=lang)
    if append and name in assets:
        asset = assets[name]
        template.frame = len([t for t in asset.templates if t.lang == lang]) + 1
        asset.templates = tuple(asset.templates) + (template,)
    else:
        old = assets.get(name)
        if old is not None:
            for t in old.templates:
                folder._template_remove(t)
        asset = MetaAsset(path=folder.path, name=name, templates=(template,))
    if doc:
        asset.doc = doc
    if search is not None:
        asset.search = parse_area(search)
    if button is not None:
        asset.button = parse_area(button)
    if similarity is not None:
        asset.similarity = float(similarity)
    if colordiff is not None:
        asset.colordiff = int(colordiff)
    if match is not None:
        asset.match = match
    if interval is not None:
        asset.interval = interval

    asset = folder._validate_asset(asset)
    for t in asset.templates:
        if not folder._template_generate(t):
            # A template whose screenshot is not on this machine (resources are never committed) stays as it is
            if t is not template and (folder.root / t.file).exists():
                logger.warning(f'No resource {t.source}, template {t.file} kept')
                continue
            raise RuntimeError(f'Failed to generate template of {name} from {t.source}')
    assets[asset.name] = asset
    folder.asset_codegen()
    logger.info(f'Asset {folder.path}/{name}: area={tuple(area)} color={tuple(color)} '
                f'templates={len(asset.templates)}')


def cmd_add(args):
    add_asset(args.folder, args.name, args.source, args.area, search=args.search, button=args.button,
              similarity=args.similarity, colordiff=args.colordiff, match=args.match,
              interval=args.interval, doc=args.doc or '', append=args.append, lang=args.lang)


def cmd_batch(args):
    with open(args.spec, encoding='utf-8') as f:
        rows = yaml.safe_load(f)
    base = os.path.dirname(os.path.abspath(args.spec))
    for row in rows:
        source = row['source']
        if not os.path.isabs(source):
            source = os.path.join(base, source)
        add_asset(row['folder'], row['name'], source, row['area'],
                  search=row.get('search'), button=row.get('button'),
                  similarity=row.get('similarity'), colordiff=row.get('colordiff'),
                  match=row.get('match'), interval=row.get('interval'),
                  doc=row.get('doc', ''), append=row.get('append', False), lang=row.get('lang', ''))


def cmd_list(args):
    folders = [args.folder] if args.folder else sorted(
        os.path.join('assets', d) for d in os.listdir(os.path.join(ROOT, 'assets'))
        if os.path.isdir(os.path.join(ROOT, 'assets', d)))
    for path in folders:
        folder = get_folder(path)
        for name, asset in sorted(folder.assets.items()):
            for t in asset.templates:
                print(f'{folder.path}/{name} frame={t.frame} area={tuple(t.area)} source={t.source}')


def cmd_del(args):
    folder = get_folder(args.folder)
    folder.asset_del(args.name)


def cmd_match(args):
    import importlib

    from module.base.button import get_button

    folder = get_folder(args.folder)
    module = importlib.import_module(folder.path.replace('/', '.') + '.asset')
    button = get_button(getattr(module, args.name))
    image = image_load(args.image)
    result = button.match(image)
    template = button.match_template(image)
    print(f'{args.name}: match={bool(result)} similarity={result.similarity:.3f} colordiff={result.colordiff:.1f} '
          f'area={tuple(result.area)} button={tuple(result.button)} | template_only={bool(template)} '
          f'similarity={template.similarity:.3f}')


def main():
    parser = argparse.ArgumentParser(prog='python -m dev_tools.asset')
    sub = parser.add_subparsers(dest='command', required=True)

    p = sub.add_parser('add', help='add or replace an asset from a screenshot')
    p.add_argument('folder')
    p.add_argument('name')
    p.add_argument('--source', required=True)
    p.add_argument('--area', required=True, help='x1,y1,x2,y2')
    p.add_argument('--search')
    p.add_argument('--button')
    p.add_argument('--similarity', type=float)
    p.add_argument('--colordiff', type=int)
    p.add_argument('--match', choices=MATCH_METHODS)
    p.add_argument('--interval', type=float)
    p.add_argument('--doc')
    p.add_argument('--lang', default='')
    p.add_argument('--append', action='store_true', help='add a template to an existing asset')
    p.set_defaults(func=cmd_add)

    p = sub.add_parser('batch', help='add assets from a yaml spec')
    p.add_argument('spec')
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser('list', help='list assets')
    p.add_argument('folder', nargs='?')
    p.set_defaults(func=cmd_list)

    p = sub.add_parser('del', help='delete an asset')
    p.add_argument('folder')
    p.add_argument('name')
    p.set_defaults(func=cmd_del)

    p = sub.add_parser('match', help='match an asset on an image')
    p.add_argument('folder')
    p.add_argument('name')
    p.add_argument('image')
    p.set_defaults(func=cmd_match)

    args = parser.parse_args()
    sys.path.insert(0, ROOT)
    args.func(args)


if __name__ == '__main__':
    main()
