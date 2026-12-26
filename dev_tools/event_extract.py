"""
Limited-time events from the game tables into tasks/event/keywords.

    python -m dev_tools.event_extract --data /path/to/AzurPromiliaData          # the root with CN/tables and JP/tables
    python -m dev_tools.event_extract --data ... --check

Tables: game_events (tabs of the events page), repeat_event_level with dungeon, enemy, stamina_chest_drop (stages of
type 100), game_events_reward (its rewards for runs won), game_events_subitem (deliveries of type 30). The dates of an
event are no table of the client, APC reads them off its page.
"""
import argparse
import json
import os
import sys

from dev_tools.keyword_extract import Module

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = 'tasks/event/keywords'
CLASSES = ('GameEvent', 'EventStage', 'EventClears', 'EventDelivery')
STAGE_EVENT = 100
DELIVERY_EVENT = 30
# finishCondition of game_events_reward: 81000|0|0|<runs> runs won
RUNS_WON = 81000
ITEM_TABLES = {3: 'common_item', 10: 'currency'}


class Tables:
    def __init__(self, folder):
        self.folder = folder
        self.versions = {}

    def load(self, name, region='CN', key='id'):
        """
        Returns:
            dict[int, dict]: Rows by their key, text columns resolved
        """
        path = os.path.join(self.folder, region, 'tables', f'{name}.json')
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        texts = next(iter((data.get('texts') or {}).values()), {})
        columns = [c['name'] for c in data['columns'] if c.get('text')]
        rows = {}
        for row in data['rows']:
            for column in columns:
                value = row.get(column)
                if value and not isinstance(value, list):
                    row[column] = texts.get(str(value), value)
            rows[row[key]] = row
        return rows

    def version(self):
        out = []
        for region in ('CN', 'JP'):
            with open(os.path.join(self.folder, region, 'version.json'), encoding='utf-8') as f:
                out.append(json.load(f))
        return out


def refs(text):
    """'3#301000#5|10#2#100' -> (('common_item', 301000, 5), ('currency', 2, 100)), other types keep their number"""
    out = []
    for part in str(text or '').split('|'):
        values = part.split('#')
        if len(values) >= 3:
            kind, ident, amount = (int(v) for v in values[:3])
            out.append((ITEM_TABLES.get(kind, str(kind)), ident, amount))
    return tuple(out)


def amount_of(items, ident):
    return sum(n for table, i, n in items if (table, i) == ('currency', ident))


def names(cn, jp, field='name'):
    return dict(cn=str(cn.get(field) or ''), en='', jp=str((jp or {}).get(field) or ''))


def generate(folder):
    """
    Returns:
        dict[str, str]: Path to content
    """
    tables = Tables(folder)
    version = tables.version()
    text = f'CN client {version[0].get("client_version", "?")}, JP client {version[1].get("client_version", "?")}'
    modules = {cls: Module(f'{FOLDER}/{name}.py', [cls], text)
               for cls, name in zip(CLASSES, ('event', 'stage', 'clears', 'delivery'))}

    def add(cls, ident, text_kwargs, **kwargs):
        name = f'{cls}_{ident}'
        modules[cls].add(cls, name, comment=text_kwargs['cn'], id=ident, name=name, **text_kwargs, **kwargs)

    events, events_jp = tables.load('game_events'), tables.load('game_events', 'JP')
    for ident, row in sorted(events.items()):
        add('GameEvent', ident, names(row, events_jp.get(ident)), type=row['type'], points=row.get('ptCurrencyId') or 0,
            quest=row.get('guideTaskId') or 0)

    dungeons, enemies = tables.load('dungeon'), tables.load('enemy')
    chests = {}
    for row in tables.load('stamina_chest_drop').values():
        # worldFilter '1|32290': the dungeon the chest stands in
        parts = str(row.get('worldFilter') or '').split('|')
        if parts[0] == '1' and len(parts) == 2:
            chests[int(parts[1])] = row
    activities = tables.load('repeat_event_activity', key='gameEventsId')
    chapters = tables.load('repeat_event_chapter')
    levels, levels_jp = tables.load('repeat_event_level'), tables.load('repeat_event_level', 'JP')
    stage_events = [i for i, row in sorted(events.items()) if row['type'] == STAGE_EVENT]
    for event in stage_events:
        points = events[event]['ptCurrencyId']
        groups = [row['levelGroup'] for _, row in sorted(chapters.items())
                  if row['group'] == activities[event]['chapterGroup']]
        chain = [row for _, row in sorted(levels.items()) if row['group'] in groups]
        for index, row in enumerate(chain, start=1):
            dungeon = dungeons[row['normalDungeonId']]
            chest = chests[row['normalDungeonId']]
            rewards = refs(chest['rewardDisplay'])
            add('EventStage', row['id'], names(row, levels_jp.get(row['id']), 'normalName'),
                event=event, index=index, dungeon_id=row['normalDungeonId'], level=dungeon['diffType'],
                stamina=amount_of(refs(chest['need']), 3), points=amount_of(rewards, points),
                bonus=amount_of(refs(row['normalExtraDropShow']), points), bonus_claims=row['normalExtraDropNum'],
                rewards=rewards, enemy_elements=enemy_elements(dungeon, enemies))
    rewards, rewards_jp = tables.load('game_events_reward'), tables.load('game_events_reward', 'JP')
    for ident, row in sorted(rewards.items()):
        condition = str(row.get('finishCondition') or '').split('|')
        if row['groupId'] in stage_events and condition[0] == str(RUNS_WON):
            add('EventClears', ident, names(row, rewards_jp.get(ident), 'description'),
                event=row['groupId'], clears=int(condition[-1]), reward=refs(row['reward']))
    items, items_jp = tables.load('game_events_subitem'), tables.load('game_events_subitem', 'JP')
    for ident, row in sorted(items.items()):
        if (events.get(row['groupId']) or {}).get('type') == DELIVERY_EVENT:
            add('EventDelivery', ident, names(row, items_jp.get(ident)), event=row['groupId'], day=row['unlockTime'],
                items=refs(row['subItem']), reward=refs(row['reward']))

    files = {module.path: tool_name(module.render()) for module in modules.values()}
    init = ['# This file was auto-generated, do not modify it manually. To generate:',
            '# ``` python -m dev_tools.event_extract --data <AzurPromiliaData> ```',
            'from .classes import *']
    init += [f'from .{os.path.basename(path)[:-3]} import *' for path in files]
    files[f'{FOLDER}/__init__.py'] = '\n'.join(init) + '\n'
    return files


def tool_name(content):
    return content.replace(
        '# ``` python -m dev_tools.keyword_extract --data <AzurPromiliaData projection> ```',
        '# ``` python -m dev_tools.event_extract --data <AzurPromiliaData> ```')


def enemy_elements(dungeon, enemies):
    """Elements of '310034#2|300113#6', the strongest kind of enemy first (enemyType 1 boss, 2 elite, 3 normal)"""
    rows = [enemies[int(part.split('#')[0])] for part in dungeon['enemy'].split('|')]
    out = []
    for row in sorted(rows, key=lambda r: r.get('enemyType') or 9):
        for element in str(row.get('element') or '').split('|'):
            if element.isdigit() and int(element) and int(element) not in out:
                out.append(int(element))
    return tuple(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', default=os.environ.get('APC_DATA_RAW'),
                        help='AzurPromiliaData root with CN/tables and JP/tables, default $APC_DATA_RAW')
    parser.add_argument('--check', action='store_true', help='only report outdated files')
    args = parser.parse_args(argv)
    if not args.data:
        parser.error('--data is required')
    changed = []
    for path, content in generate(args.data).items():
        full = os.path.join(ROOT, path)
        if os.path.exists(full):
            with open(full, encoding='utf-8') as f:
                if f.read() == content:
                    continue
        changed.append(path)
        if not args.check:
            with open(full, 'w', encoding='utf-8', newline='\n') as f:
                f.write(content)
    for path in changed:
        print(('outdated: ' if args.check else 'updated: ') + path)
    return 1 if args.check and changed else 0


if __name__ == '__main__':
    sys.exit(main())
