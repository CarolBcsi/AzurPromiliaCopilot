"""
Generate tasks/<feature>/keywords/*.py and assets/item/icons/ from game data.

The input is a projection made by AzurPromiliaData (`promilia-data project-current`), the
data repo is not a runtime dependency of APC. See docs/DATA.md.

    python -m dev_tools.keyword_extract --data /path/to/AzurPromiliaData/output/apc-3292500
    APC_DATA=/path/to/apc-3292500 python -m dev_tools.keyword_extract
    python -m dev_tools.keyword_extract --check     # exit 1 if generated files are outdated
"""
import argparse
import hashlib
import io
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = 'assets/item/icons'
ICON_SIZE = 128


def _cn(record, field='name'):
    return (record.get(field) or {}).get('zh-CN', '') or ''


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _ref(entry):
    """Projection reference -> (table, id, amount)"""
    return entry.get('table') or str(entry.get('type')), _int(entry.get('id')), _int(entry.get('amount'), None)


def _refs(entries, tables=('common_item', 'currency')):
    return tuple(_ref(e) for e in entries or () if e.get('parsed', True) and e.get('table') in tables)


class Data:
    def __init__(self, folder):
        self.folder = os.path.abspath(folder)
        self.manifest = self.load('manifest')
        if self.manifest.get('kind') != 'apc_projection' or self.manifest.get('source_kind') != 'local_client':
            raise SystemExit(f'Not a current-client APC projection: {folder}')
        self.locales = self.manifest.get('locales', [])

    def load(self, name):
        with open(os.path.join(self.folder, f'{name}.json'), encoding='utf-8') as f:
            return json.load(f)

    @property
    def version(self):
        resources = self.manifest['resource_versions']
        order = ('static_package', 'default_package', 'raw_base_package', 'raw_nostreaming_package',
                 'raw_streaming_package')
        text = f'client {self.manifest["client_version"]}, resources ' + '.'.join(resources[k] for k in order)
        for extra in self.manifest.get('extra_texts') or []:
            text += (f'\n# Data: {"/".join(extra["locales"])} texts from client {extra["client_version"]}, resources '
                     + '.'.join(extra['resource_versions'][k] for k in order))
        return text

    def texts(self, record, field='name'):
        """{lang: text} for Keyword fields"""
        values = record.get(field) or {}
        return {'cn': values.get('zh-CN', ''), 'en': values.get('en-US', ''), 'jp': values.get('ja-JP', '')}


class Module:
    """One generated python file"""

    def __init__(self, path, classes_import, version):
        self.path = path
        self.imports = classes_import
        self.version = version
        self.objects = []

    def add(self, cls, variable, comment=None, **kwargs):
        self.objects.append((cls, variable, comment, kwargs))

    def render(self):
        lines = [f'from .classes import {", ".join(sorted(self.imports))}', '',
                 '# This file was auto-generated, do not modify it manually. To generate:',
                 '# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```',
                 f'# Data: {self.version}', '']
        for cls, variable, comment, kwargs in self.objects:
            if comment:
                lines.append(f'# {comment}')
            lines.append(f'{variable} = {render(_Call(cls, kwargs), 0, force=True)}')
        return '\n'.join(lines) + '\n'


WIDTH = 120


class _Call:
    """A constructor call rendered as python code"""

    def __init__(self, name, kwargs):
        self.name = name
        self.kwargs = kwargs


def render(value, indent, prefix='', force=False):
    """Python code of `value`, wrapped to stay within WIDTH when written after `prefix` at `indent`"""
    if isinstance(value, _Call):
        flat = f'{value.name}(' + ', '.join(f'{k}={render(v, 0)}' for k, v in value.kwargs.items()) + ')'
        if not force and indent + len(prefix) + len(flat) + 1 <= WIDTH:
            return flat
        pad = ' ' * (indent + 4)
        body = ''.join(f'{pad}{k}={render(v, indent + 4, prefix=f"{k}=")},\n' for k, v in value.kwargs.items())
        return f'{value.name}(\n{body}{" " * indent})'
    if isinstance(value, tuple):
        flat = '(' + ', '.join(render(v, 0) for v in value) + (',)' if len(value) == 1 else ')')
        if indent + len(prefix) + len(flat) + 1 <= WIDTH or not value:
            return flat
        pad = ' ' * (indent + 4)
        body = ''.join(f'{pad}{render(v, indent + 4)},\n' for v in value)
        return f'(\n{body}{" " * indent})'
    return repr(value)


class Generator:
    def __init__(self, data: Data):
        self.data = data
        self.files = {}  # path -> content (str or bytes)
        self.items_used = set()  # (table, id)
        self.icon_index = {}

    def module(self, feature, name, classes):
        return Module(f'tasks/{feature}/keywords/{name}.py', classes, self.data.version)

    def kw(self, record, cls, ident, field='name'):
        return dict(id=ident, name=f'{cls}_{ident}', **self.data.texts(record, field))

    def use(self, refs):
        for ref in refs:
            if ref[0] in ('common_item', 'currency'):
                self.items_used.add((ref[0], ref[1]))
        return refs

    def finish(self, feature, modules):
        names = []
        for module in modules:
            self.files[module.path] = module.render()
            names.append(os.path.basename(module.path)[:-3])
        init = ['# This file was auto-generated, do not modify it manually. To generate:',
                '# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```',
                'from .classes import *']
        init += [f'from .{name} import *' for name in names]
        self.files[f'tasks/{feature}/keywords/__init__.py'] = '\n'.join(init) + '\n'

    """
    Features
    """

    def gen_dungeon(self):
        rows = self.data.load('daily_stages')
        tabs, families = {}, defaultdict(list)
        for row in rows:
            tabs[_int(row['tab'])] = row
            families[_int(row['family'])].append(row)
        tab_module = self.module('dungeon', 'tab', ['DailyDungeonTab'])
        for tab, row in sorted(tabs.items(), key=lambda x: (x[1]['tab_sort'] or 0, x[0])):
            tab_module.add('DailyDungeonTab', f'DailyDungeonTab_{tab}', id=tab, name=f'DailyDungeonTab_{tab}',
                           **self.data.texts(row, 'tab_name'), sort=row['tab_sort'] or 0)
        module = self.module('dungeon', 'dungeon', ['DailyDungeon', 'DailyStage'])
        for family, stages in sorted(families.items(), key=lambda x: (x[1][0]['tab_sort'] or 0,
                                                                         x[1][0]['family_sort'] or 0, x[0])):
            stages.sort(key=lambda r: r['difficulty'])
            top = stages[-1]
            kwargs = self.kw(top, 'DailyDungeon', family)
            kwargs.update(
                tab=_int(top['tab']), sort=top['family_sort'] or 0,
                difficulties=tuple(r['difficulty'] for r in stages),
                stages=tuple(_Call('DailyStage', dict(
                    difficulty=r['difficulty'], stage_id=_int(r['id']), dungeon_id=_int(r['dungeon_id']),
                    stamina=_int(r['cost'][0]['amount']), recommended_level=r['recommended_level'],
                    unlock=r['unlock'])) for r in stages),
                reward_preview=self.use(_refs(top['reward_preview'])),
            )
            module.add('DailyDungeon', kwargs['name'], comment=f'{kwargs["cn"]} / {_cn(top, "tab_name")}', **kwargs)
        self.finish('dungeon', [tab_module, module])

    def gen_crisis(self):
        rows = self.data.load('crisis_stages')
        levels = {}
        module = self.module('crisis', 'crisis', ['CrisisStage'])
        for row in sorted(rows, key=lambda r: (r['difficulty'], r['sort'], _int(r['id']))):
            levels.setdefault(row['difficulty'], row)
            kwargs = self.kw(row, 'CrisisStage', _int(row['id']))
            kwargs.update(kind=row['kind'], difficulty=row['difficulty'], recommended_level=row['recommended_level'],
                          dungeon_id=_int(row['dungeon_id']), sort=row['sort'],
                          cost=self.use(_refs(row['cost'])), reward_preview=self.use(_refs(row['reward_preview'])),
                          unlock=row['unlock'])
            module.add('CrisisStage', kwargs['name'], comment=kwargs['cn'], **kwargs)
        diff = self.module('crisis', 'difficulty', ['CrisisDifficulty'])
        for level, row in sorted(levels.items()):
            diff.add('CrisisDifficulty', f'CrisisDifficulty_{level}', id=level, name=f'CrisisDifficulty_{level}',
                     cn='', en='', jp='', difficulty=level, unlock_level=row['difficulty_unlock_level'] or 0)
        self.finish('crisis', [diff, module])

    def gen_weekly(self):
        groups = defaultdict(list)
        for row in self.data.load('weekly_stages'):
            groups[_int(row['group'])].append(row)
        module = self.module('weekly', 'weekly', ['WeeklyBoss', 'WeeklyStage'])
        for group, stages in sorted(groups.items()):
            stages.sort(key=lambda r: r['difficulty'])
            top = stages[-1]
            kwargs = self.kw(stages[0], 'WeeklyBoss', group)
            body = tuple(_Call('WeeklyStage', dict(
                difficulty=r['difficulty'], stage_id=_int(r['id']), dungeon_id=_int(r['dungeon_id']),
                cost=self.use(_refs(r['cost'])), recommended_level=r['recommended_level'] or 0,
                unlock=r['unlock'])) for r in stages)
            kwargs.update(sort=stages[0]['sort'], difficulties=tuple(r['difficulty'] for r in stages),
                          stages=body, reward_preview=self.use(_refs(top['reward_preview'])))
            module.add('WeeklyBoss', kwargs['name'], comment=kwargs['cn'], **kwargs)
        self.finish('weekly', [module])

    def gen_daily(self):
        module = self.module('daily', 'activity', ['ActivityQuest'])
        for row in sorted(self.data.load('activity_quests'), key=lambda r: _int(r['id'])):
            kwargs = self.kw(row, 'ActivityQuest', _int(row['id']))
            kwargs.update(tab=row['tab'], target=row['target'], points=row['points'], jump=row['jump'] or 0,
                          condition=row['finish_condition'])
            module.add('ActivityQuest', kwargs['name'], comment=kwargs['cn'], **kwargs)
        self.finish('daily', [module])

    def gen_battle_pass(self):
        module = self.module('battle_pass', 'task', ['BattlePassTask'])
        for row in sorted(self.data.load('battle_pass_tasks'), key=lambda r: _int(r['id'])):
            kwargs = self.kw(row, 'BattlePassTask', _int(row['id']))
            exp = _refs(row['exp'])
            kwargs.update(tab=row['tab'], target=row['target'], exp=exp[0][2] if exp else 0, jump=row['jump'] or 0,
                          condition=row['condition'])
            module.add('BattlePassTask', kwargs['name'], comment=kwargs['cn'], **kwargs)
        self.finish('battle_pass', [module])

    def gen_home(self):
        items = {(i['table'], _int(i['id'])): i for i in self.data.load('items')}
        modules = []
        # Buildings, by group
        groups = defaultdict(list)
        for row in self.data.load('home_buildings'):
            groups[_int(row['group'])].append(row)
        building = self.module('home', 'building', ['HomeBuilding'])
        for group, rows in sorted(groups.items()):
            rows.sort(key=lambda r: (r['level'], _int(r['id'])))
            kwargs = self.kw(rows[0], 'HomeBuilding', group, field='group_name')
            if not kwargs['cn']:
                kwargs.update(self.data.texts(rows[0]))
            tabs = tuple(sorted({t for r in rows for t in r['production_tabs']}, key=_int))
            kwargs.update(type=rows[0]['type'] or 0, levels=tuple(_int(r['id']) for r in rows), tabs=tabs)
            building.add('HomeBuilding', kwargs['name'], comment=kwargs['cn'], **kwargs)
        modules.append(building)
        # Production recipes
        product = self.module('home', 'product', ['HomeProduct'])
        for row in sorted(self.data.load('home_recipes'), key=lambda r: _int(r['id'])):
            output = _refs(row['output'])
            if not output:
                continue
            kwargs = self.kw(row, 'HomeProduct', _int(row['id']))
            kwargs.update(output=self.use(output)[0], materials=self.use(_refs(row['materials'])),
                          time=row['time_seconds'] or 0, tab=row['tab'], type=row['type'])
            product.add('HomeProduct', kwargs['name'], comment=kwargs['cn'], **kwargs)
        modules.append(product)
        # Cooking
        cooking = self.module('home', 'cooking', ['HomeCooking', 'Material'])
        for row in sorted(self.data.load('home_cooking'), key=lambda r: _int(r['id'])):
            kwargs = self.kw(row, 'HomeCooking', _int(row['id']))
            materials = []
            for m in row['materials']:
                ids = tuple(_int(o['id']) for o in m['options'])
                self.use(tuple(('common_item', i, None) for i in ids))
                materials.append(_Call('Material', dict(amount=_int(m['amount']), items=ids)))
            variants = []
            for v in row['variants']:
                out = _refs(v['output'])
                self.use(out)
                variants.append((v['quality'], _int(v['recipe'].split(':')[1]), out[0][1] if out else 0))
            time = next((v['time_seconds'] for v in row['variants'] if v['quality'] == 1), 0) or 0
            kwargs.update(materials=tuple(materials),
                          variants=tuple(variants), time=time)
            cooking.add('HomeCooking', kwargs['name'], comment=kwargs['cn'], **kwargs)
        modules.append(cooking)
        # Seeds, named after the seed item
        seed = self.module('home', 'seed', ['HomeSeed'])
        for row in sorted(self.data.load('home_seeds'), key=lambda r: _int(r['id'])):
            seed_item = _int((row['seed_item'] or ':0').split(':')[1])
            item = items.get(('common_item', seed_item))
            kwargs = self.kw(item or row, 'HomeSeed', _int(row['id']))
            harvest = row['harvest'][0] if row['harvest'] else None
            self.use((('common_item', seed_item, None),))
            if harvest:
                self.use((('common_item', _int(harvest['id']), None),))
            kwargs.update(crop=_cn(row), crop_id=_int(row['crop_id']), star=row['star'], seed_item=seed_item,
                          harvest=(_int(harvest['id']), harvest['min']) if harvest else (0, 0),
                          grow_seconds=row['grow_seconds'] or 0, need_water=row['need_water'] or 0)
            seed.add('HomeSeed', kwargs['name'], comment=kwargs['cn'], **kwargs)
        modules.append(seed)
        # Foods
        food = self.module('home', 'food', ['HomeFood'])
        for row in sorted(self.data.load('home_foods'), key=lambda r: _int(r['id'])):
            kwargs = self.kw(row, 'HomeFood', _int(row['id']))
            self.use((('common_item', _int(row['id']), None),))
            kwargs.update(food_type=row['food_type'] or 0, pet_satiety=row['pet_satiety'] or 0,
                          hero_satiety=row['hero_satiety'] or 0)
            food.add('HomeFood', kwargs['name'], comment=kwargs['cn'], **kwargs)
        modules.append(food)
        # Orders
        order = self.module('home', 'order', ['HomeOrder'])
        for row in sorted(self.data.load('home_orders'), key=lambda r: _int(r['id'])):
            kwargs = self.kw(row, 'HomeOrder', _int(row['id']))
            kwargs.update(level=row['level'], faction=row['faction'], needs=self.use(_refs(row['needs'])),
                          reward=self.use(_refs(row['reward'])))
            order.add('HomeOrder', kwargs['name'], comment=kwargs['cn'], **kwargs)
        modules.append(order)
        self.finish('home', modules)

    def gen_items(self):
        """Items referenced by the other features, plus the stamina items"""
        icons = {}
        icons_path = os.path.join(self.data.folder, 'icons.json')
        if os.path.exists(icons_path):
            icons = {i['icon']: i for i in self.data.load('icons') if i['status'] == 'exported'}
        for row in self.data.load('stamina'):
            if row['key'].split(':')[0] in ('common_item', 'currency'):
                self.items_used.add((row['key'].split(':')[0], _int(row['id'])))
        rows = {(i['table'], _int(i['id'])): i for i in self.data.load('items')}
        modules = {'common_item': self.module('item', 'item', ['Item']),
                   'currency': self.module('item', 'currency', ['Currency'])}
        for key in sorted(self.items_used):
            row = rows.get(key)
            if row is None:
                continue
            table, ident = key
            cls = 'Item' if table == 'common_item' else 'Currency'
            kwargs = self.kw(row, cls, ident)
            icon_file = self.icon(icons.get(row['icon']), key) if row['icon'] else ''
            kwargs.update(quality=row['quality'] or 0, type=row['type'] or 0, icon=row['icon'] or '',
                          icon_file=icon_file)
            modules[table].add(cls, kwargs['name'], comment=kwargs['cn'], **kwargs)
        self.finish('item', [modules['currency'], modules['common_item']])
        index = {'source': self.data.version, 'size': ICON_SIZE, 'icons': dict(sorted(self.icon_index.items()))}
        self.files[f'{ICON_DIR}/index.json'] = json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True) + '\n'

    def icon(self, record, key):
        """Convert an exported game icon to a content-addressed webp template"""
        if record is None:
            return ''
        source = os.path.join(self.data.folder, record['file'])
        if not os.path.exists(source):
            return ''
        name = record['sha256'][:16] + '.webp'
        path = f'{ICON_DIR}/{name}'
        entry = self.icon_index.get(record['icon'])
        if entry is None:
            from PIL import Image
            with Image.open(source) as image:
                image = image.convert('RGBA')
                image.thumbnail((ICON_SIZE, ICON_SIZE), Image.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format='WEBP', lossless=True, exact=True)
                size = image.size
            self.files[path] = buffer.getvalue()
            entry = self.icon_index[record['icon']] = {
                'file': name, 'source_sha256': record['sha256'], 'source_size': [record['width'], record['height']],
                'size': list(size), 'items': []}
        entry['items'].append(f'{key[0]}:{key[1]}')
        return path

    def generate(self):
        # Items last: they collect the references of the other features
        self.gen_dungeon()
        self.gen_crisis()
        self.gen_weekly()
        self.gen_daily()
        self.gen_battle_pass()
        self.gen_home()
        self.gen_items()
        return self.files


def write(files, root=ROOT, check=False):
    """Write changed files only, remove stale icons. Returns the list of changed paths."""
    changed = []
    for path, content in sorted(files.items()):
        full = os.path.join(root, path)
        data = content.encode('utf-8') if isinstance(content, str) else content
        old = None
        if os.path.exists(full):
            with open(full, 'rb') as f:
                old = f.read()
        if old == data:
            continue
        changed.append(path)
        if not check:
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'wb') as f:
                f.write(data)
    icon_dir = os.path.join(root, ICON_DIR)
    if os.path.isdir(icon_dir):
        for name in sorted(os.listdir(icon_dir)):
            path = f'{ICON_DIR}/{name}'
            if name.endswith('.webp') and path not in files:
                changed.append(path)
                if not check:
                    os.remove(os.path.join(root, path))
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', default=os.environ.get('APC_DATA'),
                        help='AzurPromiliaData project-current output, default $APC_DATA')
    parser.add_argument('--check', action='store_true', help='only report outdated files')
    args = parser.parse_args(argv)
    if not args.data:
        parser.error('--data or APC_DATA is required')
    files = Generator(Data(args.data)).generate()
    changed = write(files, check=args.check)
    for path in changed:
        print(('outdated: ' if args.check else 'updated: ') + path)
    digest = hashlib.sha256(''.join(sorted(files)).encode()).hexdigest()[:12]
    print(f'{len(files)} files, {len(changed)} changed, index {digest}')
    return 1 if args.check and changed else 0


if __name__ == '__main__':
    sys.exit(main())
