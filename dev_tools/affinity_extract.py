"""
Generate tasks/affinity/keywords/affinity.py: character affinity (好感) of the game tables.

- hero_favorability_gift: the gifts, what one gives (normalValue, favourValue for the characters in favourHero);
- hero_favorability_exp: affinity to the next level (level 0 to 10);
- hero_favorability_info: per character and level, the stat bonus (levelUpAttribute) and the reward;
- game: HERO_FAVORABILITY_GIFT_NUM (gifts a character takes a day) and HERO_FAVORABILITY_ALL_GIFT_NUM.

Reads the raw tables of AzurPromiliaData (CN/tables, JP/tables for the Japanese names); the data repo is not a
runtime dependency, the generated module is committed (docs/DATA.md).

    python -m dev_tools.affinity_extract --data /path/to/AzurPromiliaData
    python -m dev_tools.affinity_extract --data ... --check      # exit 1 if affinity.py is outdated
"""
import argparse
import json
import os
import sys

from dev_tools.keyword_extract import Module

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = 'tasks/affinity/keywords/affinity.py'
# Item type of the reward strings: 10#<currency>#<n>, 3#<common_item>#<n>
REWARD_TABLES = {'10': 'currency', '3': 'common_item'}


def load(folder, server, name):
    path = os.path.join(folder, server, 'tables', f'{name}.json')
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def texts(table, lang):
    return table['texts'].get(lang, {}) if table else {}


def text_of(table, key, lang='zh-CN'):
    return texts(table, lang).get(str(key), '')


def version(folder):
    path = os.path.join(folder, 'apc', 'manifest.json')
    if not os.path.exists(path):
        return 'CN tables'
    with open(path, encoding='utf-8') as f:
        manifest = json.load(f)
    return f"client {manifest.get('client_version', '')}, data {manifest.get('data_version', '')}"


def parse_reward(text):
    """'10#2#20000|3#400002#5' -> (('currency', 2, 20000), ('common_item', 400002, 5))"""
    out = []
    for part in str(text or '').split('|'):
        fields = part.split('#')
        if len(fields) == 3 and fields[0] in REWARD_TABLES:
            out.append((REWARD_TABLES[fields[0]], int(fields[1]), int(fields[2])))
    return tuple(out)


def parse_attribute(text):
    """'2001#6' -> ((2001, 6),)"""
    out = []
    for part in str(text or '').split('|'):
        fields = part.split('#')
        if len(fields) == 2 and fields[0].isdigit():
            out.append((int(fields[0]), int(fields[1])))
    return tuple(out)


def jp_names(folder, name, key='id', column='name'):
    """Row id -> Japanese text of the JP client, same table and row ids"""
    table = load(folder, 'JP', name)
    if table is None:
        return {}
    lang = next(iter(table['texts']), None)
    return {r[key]: texts(table, lang).get(str(r[column]), '') for r in table['rows']}


def generate(folder):
    gifts = load(folder, 'CN', 'hero_favorability_gift')
    exp = load(folder, 'CN', 'hero_favorability_exp')
    info = load(folder, 'CN', 'hero_favorability_info')
    game = {r['title']: r['value'] for r in load(folder, 'CN', 'game')['rows']}
    gifts_jp = jp_names(folder, 'hero_favorability_gift')
    info_jp = jp_names(folder, 'hero_favorability_info')

    module = Module(OUTPUT, ['AffinityGift', 'AffinityHero'], version(folder))
    for row in sorted(gifts['rows'], key=lambda r: r['id']):
        cn = text_of(gifts, row['name'])
        module.add('AffinityGift', f'AffinityGift_{row["id"]}', comment=cn, **dict(
            id=row['id'], name=f'AffinityGift_{row["id"]}', cn=cn, en='', jp=gifts_jp.get(row['id'], ''),
            normal=row['normalValue'],
            favour=row['favourValue'],
            heroes=tuple(int(h) for h in str(row['favourHero']).split('|') if h.strip()),
        ))

    levels = {}
    names = {}
    for row in info['rows']:
        levels.setdefault(row['heroId'], []).append(row)
        names.setdefault(row['heroId'], (text_of(info, row['name']), info_jp.get(row['id'], '')))
    for hero in sorted(levels):
        rows = sorted(levels[hero], key=lambda r: r['favorabilityLevel'])
        cn, jp = names[hero]
        module.add('AffinityHero', f'AffinityHero_{hero}', comment=cn, **dict(
            id=hero, name=f'AffinityHero_{hero}', cn=cn, en='', jp=jp,
            attributes=tuple((r['favorabilityLevel'], parse_attribute(r['levelUpAttribute'])) for r in rows
                             if r['levelUpAttribute']),
            rewards=tuple((r['favorabilityLevel'], parse_reward(r['reward'])) for r in rows if r['reward']),
        ))

    steps = tuple(r['favorabilityExp'] for r in sorted(exp['rows'], key=lambda r: r['favorabilityLevel'])
                  if r['favorabilityExp'] > 0)
    content = module.render()
    content = content.replace(
        '# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```',
        '# ``` python -m dev_tools.affinity_extract --data <AzurPromiliaData> ```')
    content = content.replace(
        f'# Data: {version(folder)}\n',
        f'# Data: {version(folder)}\n\n'
        f'# Affinity from each level to the next, level 0 to the top level (hero_favorability_exp)\n'
        f'AFFINITY_STEPS = {steps!r}\n'
        f'# Gifts a character takes a day (game HERO_FAVORABILITY_GIFT_NUM)\n'
        f'GIFTS_PER_CHARACTER = {int(game["HERO_FAVORABILITY_GIFT_NUM"])}\n'
        f'# game HERO_FAVORABILITY_ALL_GIFT_NUM, no cap of the gifts of a day (12-18: 22 gifts taken)\n'
        f'GIFTS_PER_DAY = {int(game["HERO_FAVORABILITY_ALL_GIFT_NUM"])}\n')
    return content, len(gifts['rows']), len(levels)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', default=os.environ.get('APC_DATA_RAW'),
                        help='AzurPromiliaData root with CN/tables, default $APC_DATA_RAW')
    parser.add_argument('--check', action='store_true', help='only report if the generated file is outdated')
    args = parser.parse_args(argv)
    if not args.data:
        parser.error('--data is required')
    content, gifts, heroes = generate(args.data)
    path = os.path.join(ROOT, OUTPUT)
    old = open(path, encoding='utf-8').read() if os.path.exists(path) else None
    if old == content:
        print(f'{OUTPUT}: up to date, {gifts} gifts, {heroes} characters')
        return 0
    if args.check:
        print(f'{OUTPUT}: outdated')
        return 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    print(f'{OUTPUT}: written, {gifts} gifts, {heroes} characters')
    return 0


if __name__ == '__main__':
    sys.exit(main())
