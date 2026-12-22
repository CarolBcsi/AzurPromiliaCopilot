"""
Generate tasks/grow/keywords/gear_advice.py: the gear the game itself recommends for each character.

- accessory_set: the gear sets, with the skills of their 2 and 4 piece effect;
- accessory_recommend: per character and 星识等级 (15, 30, 45) one piece of gear for each slot.

Reads the raw tables of AzurPromiliaData (output/tables-<version>/tables); the data repo is not a runtime dependency,
the generated module is committed (docs/DATA.md).

    python -m dev_tools.gear_extract --tables /path/to/tables-35614636 [--tables-jp /path/to/tables-jp-3538220]
    python -m dev_tools.gear_extract --tables ... --check      # exit 1 if gear_advice.py is outdated
"""
import argparse
import json
import os
import sys

from dev_tools.keyword_extract import Module

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = 'tasks/grow/keywords/gear_advice.py'


def load(folder, name):
    with open(os.path.join(folder, 'tables', f'{name}.json'), encoding='utf-8') as f:
        return json.load(f)


def names(folder, name):
    """Row id -> text of the column `name`, {} without a folder"""
    if not folder:
        return {}
    table = load(folder, name)
    texts = next(iter(table['texts'].values()), {})
    return {r['id']: texts.get(str(r['name']), '') for r in table['rows']}


def parse_skills(text):
    """'2#19998200|4#19998201' -> ((2, 19998200), (4, 19998201))"""
    return tuple(tuple(int(x) for x in part.split('#')) for part in text.split('|') if part)


def generate(tables, tables_jp=None):
    version = f'resources {os.path.basename(os.path.normpath(tables)).removeprefix("tables-")}'
    module = Module(OUTPUT, ['GearAdvice', 'GearSet'], version)
    cn, jp = names(tables, 'accessory_set'), names(tables_jp, 'accessory_set')
    for row in sorted(load(tables, 'accessory_set')['rows'], key=lambda r: r['id']):
        ident = row['id']
        module.add('GearSet', f'GearSet_{ident}', comment=cn[ident], id=ident, name=f'GearSet_{ident}', cn=cn[ident],
                   en='', jp=jp.get(ident, ''), skills=parse_skills(row['skill']))
    rows = load(tables, 'accessory_recommend')['rows']
    for row in sorted(rows, key=lambda r: (r['heroId'], r['lv'])):
        ident = row['heroId'] * 100 + row['lv']
        module.add('GearAdvice', f'GearAdvice_{ident}', id=ident, name=f'GearAdvice_{ident}', cn='', en='', jp='',
                   hero=row['heroId'], level=row['lv'], gear=tuple(row[f'recommend{i}'] for i in range(1, 6)))
    content = module.render().replace(
        '# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```',
        '# ``` python -m dev_tools.gear_extract --tables <AzurPromiliaData>/output/tables-<version> ```')
    return content, len(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tables', required=True, help='folder with tables/accessory_recommend.json')
    parser.add_argument('--tables-jp', help='the same of the JP client, for the Japanese names')
    parser.add_argument('--check', action='store_true', help='only report if the generated file is outdated')
    args = parser.parse_args(argv)
    content, count = generate(args.tables, args.tables_jp)
    path = os.path.join(ROOT, OUTPUT)
    old = open(path, encoding='utf-8').read() if os.path.exists(path) else None
    if old == content:
        print(f'{OUTPUT}: up to date, {count} rows')
        return 0
    if args.check:
        print(f'{OUTPUT}: outdated')
        return 1
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    print(f'{OUTPUT}: written, {count} rows')
    return 0


if __name__ == '__main__':
    sys.exit(main())
