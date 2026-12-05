"""
Extract extra open-world exploration & respawning gather placements from AzurPromiliaData:
- `reborn_eggs`: 98 wild Kibo Egg spawn points (world_reborn_pos groups 1501 & 1502)
- `reborn_chests`: 97 daily-respawning Silver Chest / Mimic spots (groups 1007..1012, 1020..1023)
- `scenic`: 18 Scenic Photo Points (`景观点`, explore.json exploreType=4)
- `puzzle_spawners`: element attribute & blueprint metadata for kibo_puzzle / spirit_puzzle / creature_puzzle

Run:
    .venv/bin/python -m dev_tools.explore_extra_extract
"""
import json
import re
from pathlib import Path

DATA_ROOT = Path('/root/AzurPromiliaData/output/tables-3325092/tables')
OUT_PATH = Path('assets/map/explore_extra.json')

SCENE_TO_PLANE = {100: 100000, 101: 101000, 200: 200000}
EGG_GROUPS = {1501, 1502}
CHEST_GROUPS = {1007, 1008, 1009, 1010, 1011, 1012, 1020, 1021, 1022, 1023}

ELEMENT_NAMES = {
    1: '火',
    2: '风',
    3: '地',
    4: '木',
    5: '冰',
    6: '水',
    7: '雷',
    8: '光',
    9: '暗',
}
_PUZZLE_ATTR_RE = re.compile(r'puzzleAttrs#(\d+)')


def _parse_pos(raw: str):
    x, y, z = map(float, str(raw).split('|'))
    return round(x, 3), round(z, 3), round(y, 3)


def extract(tables_dir: Path = DATA_ROOT) -> dict:
    wrp = json.loads((tables_dir / 'world_reborn_pos.json').read_text(encoding='utf-8'))
    wrg = json.loads((tables_dir / 'world_reborn_group.json').read_text(encoding='utf-8'))
    wrg_map = {int(r['id']): r for r in wrg['rows']}

    reborn_eggs: dict[str, list] = {'100000': [], '101000': []}
    reborn_chests: dict[str, list] = {'100000': [], '101000': [], '200000': []}
    groups_meta: dict[str, dict] = {}

    for r in wrp['rows']:
        plane = SCENE_TO_PLANE.get(int(r.get('sceneId', 0)))
        if plane is None:
            continue
        gid = int(r.get('groupId', 0))
        x, z, y = _parse_pos(r['position'])
        row = [x, z, y, int(r['id']), gid]
        if gid in EGG_GROUPS:
            reborn_eggs.setdefault(str(plane), []).append(row)
        elif gid in CHEST_GROUPS:
            reborn_chests.setdefault(str(plane), []).append(row)
        if gid in EGG_GROUPS or gid in CHEST_GROUPS:
            g = wrg_map.get(gid, {})
            groups_meta[str(gid)] = {
                'cycle': str(g.get('rebornCycle', '')),
                'quantity': int(g.get('rebornQuantity', 0) or 0),
                'type': int(g.get('type', 0) or 0),
            }

    # Scenic photo points (exploreType == 4)
    ex = json.loads((tables_dir / 'explore.json').read_text(encoding='utf-8'))
    wm_cache = {}
    for scene in (100, 101):
        wm = json.loads((tables_dir / f'worldmap_{scene}.json').read_text(encoding='utf-8'))
        wm_cache[scene] = {int(r['id']): r for r in wm['rows']}

    scenic: dict[str, list] = {'100000': [], '101000': []}
    for r in ex['rows']:
        if int(r.get('exploreType', 0) or 0) != 4:
            continue
        scene = int(r.get('regionid', 0) or 0)
        plane = SCENE_TO_PLANE.get(scene)
        if plane is None:
            continue
        wm = wm_cache.get(scene, {})
        for token in str(r.get('condition', '')).split('|'):
            if token.isdigit() and int(token) in wm:
                obj = wm[int(token)]
                x, z, y = _parse_pos(obj['position'])
                scenic[str(plane)].append([
                    x, z, y,
                    int(obj['id']),
                    int(r['id']),
                    int(r.get('areaid', 0) or 0),
                ])
                break

    # Puzzle spawner element metadata from world_spawner + world_blueprint
    sp = json.loads((tables_dir / 'world_spawner.json').read_text(encoding='utf-8'))
    stxt = sp.get('texts', {}).get('zh-CN', {})
    bp = json.loads((tables_dir / 'world_blueprint.json').read_text(encoding='utf-8'))
    bp_map = {int(r['id']): r for r in bp['rows']}

    puzzle_spawners: dict[str, dict] = {}
    for r in sp['rows']:
        ot = int(r.get('objectType', 0) or 0)
        if ot not in (161, 162, 18, 14):
            continue
        sid = int(r['id'])
        bpid = int(r.get('blueprint', 0) or 0)
        bprow = bp_map.get(bpid, {})
        m = _PUZZLE_ATTR_RE.search(str(bprow.get('param', '')))
        elem_id = int(m.group(1)) if m else 0
        kind = {161: 'kibo_puzzle', 162: 'spirit_puzzle', 18: 'creature_puzzle', 14: 'repair'}[ot]
        name = stxt.get(str(r.get('name', '')), '')
        if elem_id or sid == 26013 or ot in (161, 162, 18):
            puzzle_spawners[str(sid)] = {
                'kind': kind,
                'name': name,
                'blueprint': bpid,
                'element_id': elem_id,
                'element': ELEMENT_NAMES.get(elem_id, ''),
            }

    return {
        'columns': {
            'reborn_eggs': ['x', 'z', 'y', 'id', 'group'],
            'reborn_chests': ['x', 'z', 'y', 'id', 'group'],
            'scenic': ['x', 'z', 'y', 'id', 'explore_id', 'area_id'],
        },
        'groups': groups_meta,
        'reborn_eggs': reborn_eggs,
        'reborn_chests': reborn_chests,
        'scenic': scenic,
        'puzzle_spawners': puzzle_spawners,
    }


def main():
    payload = extract()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(
        f'Wrote {OUT_PATH}: '
        f'reborn_eggs={{p: len(v) for p, v in payload["reborn_eggs"].items()}} -> '
        f'{ {p: len(v) for p, v in payload["reborn_eggs"].items()} }, '
        f'reborn_chests={ {p: len(v) for p, v in payload["reborn_chests"].items()} }, '
        f'scenic={ {p: len(v) for p, v in payload["scenic"].items()} }, '
        f'puzzle_spawners={len(payload["puzzle_spawners"])}'
    )


if __name__ == '__main__':
    main()
