"""
Extract all open-world Exploration Challenges (`探索挑战`, objectType=101 -> playable.json) from AzurPromiliaData
into `assets/map/minigames.json` and `assets/map/minigames_exploration.json`.

Every entry carries:
- `plane` (100000 / 101000), `region_id` (sub-region MapRegion id), `worldmap_id`, `playable_id`, `type`
- 3D world anchor `[x, z, y]` (same convention as `explore_extra.json`: horizontal `(x, z)`, altitude `y`)
- `scores`: parsed 3-star thresholds from `playable.playScore` (empty list for 1-shot challenges)
- `rewards`: `statusReward` / `stepRewards` strings (non-empty for exploration-counting challenges)
- `flags`: `[isForbidFly, isForbidMount, canRestart, range, aoiRange]`
- `appear`: `worldmap.appearCond`
- `objects`: merged relative sub-object list `[obj_idx, spawner_id, dx, dz, dy, expand_id, tag?]` from both
  `playable.objectAoiRanges` and `playable_object.json` (deduplicated by `(obj_idx, spawner_id)`), enabling
  exact 3D coordinate guidance for `指路草`, `风铃草`, `巡灵踏板` Hamiltonian paths, `守护宝箱` camps,
  `坐骑挑战` / `变身菜鸡` / `变身滚地犰` / `变身绵羊` courses, and `花灵演奏`.

Run:
    .venv/bin/python -m dev_tools.minigames_extract
"""
import json
import re
from collections import defaultdict
from pathlib import Path

from tasks.map.keywords import MapRegion

DATA_ROOT = Path('/root/AzurPromiliaData/output/tables-3325092/tables')
OUT_PATH = Path('assets/map/minigames.json')
EXPLORATION_PATH = OUT_PATH.with_name('minigames_exploration.json')
SCENE_TO_PLANE = {100: 100000, 101: 101000}
PLAYABLE_PATH = re.compile(r'Assets/ResourcesAssets/Config/World/Playable/Item/playable_([0-9]+)\.asset', re.I)


def _parse_pos(raw: str) -> tuple[float, float, float]:
    x, y, z = map(float, str(raw).split('|'))
    return round(x, 3), round(z, 3), round(y, 3)


def _parse_scores(raw: str) -> list[int]:
    out = []
    for tok in str(raw or '').split('|'):
        tok = tok.strip()
        if tok.isdigit():
            out.append(int(tok))
    return out


def _parse_objects(pl_row: dict, po_rows: list[dict]) -> list[list]:
    merged: dict[tuple[int, int], list] = {}
    for tok in str(pl_row.get('objectAoiRanges', '') or '').split('|'):
        parts = tok.split('#')
        if len(parts) >= 5 and parts[0].lstrip('-').isdigit() and parts[1].isdigit():
            try:
                oidx = int(parts[0])
                sid = int(parts[1])
                dx, dy, dz = float(parts[2]), float(parts[3]), float(parts[4])
                merged[(oidx, sid)] = [oidx, sid, round(dx, 3), round(dz, 3), round(dy, 3), 0]
            except ValueError:
                continue
    for po in po_rows:
        try:
            oidx = int(po.get('objectId', 0) or 0)
            sid = int(po.get('spawnerId', 0) or 0)
            dx, dz, dy = _parse_pos(po.get('position', '0|0|0'))
            eid = int(po.get('expandId', 0) or 0)
        except ValueError:
            continue
        key = (oidx, sid)
        if key in merged:
            if eid:
                merged[key][5] = eid
        else:
            merged[key] = [oidx, sid, dx, dz, dy, eid]
    return [merged[k] for k in sorted(merged)]


def _index_playables(playables: dict) -> dict[int, dict]:
    """Key rich records by container path. Several distinct assets share a MonoBehaviour m_Name.

    Prefer full asset paths as keys so a duplicate name cannot erase a record before import.
    Existing numeric keys remain supported. An explicit path takes precedence over a name-derived ID.
    """
    indexed = {}
    for key, record in playables.items():
        path = str(record.get('path', key))
        if 'path' not in record and path.isdecimal():
            pid = int(path)
        else:
            match = PLAYABLE_PATH.fullmatch(path)
            if not match:
                raise ValueError(f'Invalid playable asset path: {path!r}')
            if PLAYABLE_PATH.fullmatch(str(key)) and path.lower() != str(key).lower():
                raise ValueError(f'Conflicting playable asset paths: {key!r} and {path!r}')
            pid = int(match[1])
        if pid in indexed:
            raise ValueError(f'Duplicate playable asset for {pid}')
        indexed[pid] = record
    return indexed


def _merge_monobehaviour(entry: dict, mb: dict) -> None:
    """
    Enrich a static table entry with full `MonoBehaviour` `playable_<id>.asset` sub-objects & params
    (recovering all `addPlayableAoiItem=0` reward chests, race checkpoints, chick seeds, and tags).
    """
    params = {f'{key}_param': mb[key] for key in ('str', 'flt', 'int') if mb.get(key)}
    mb_objs = mb.get('objects') or []
    if not mb_objs:
        entry.update(params)
        return
    # Preserve exact MonoBehaviour array order (crucial for T02 race rings, T06 orbs, T09 sz indices!)
    static = {(o[0], o[1]): o for o in entry.get('objects', ())}
    offsets = []
    merged_list = []
    seen_coords = set()
    for seq_i, mo in enumerate(mb_objs):
        oidx, sid, dx, dz, dy = int(mo[0]), int(mo[1]), float(mo[2]), float(mo[3]), float(mo[4])
        tag = str(mo[5] or '') if len(mo) > 5 else ''
        obj = static.get((oidx, sid))
        eid = obj[5] if obj and len(obj) > 5 else 0
        if oidx and obj:
            offsets.append(max(abs(dx - obj[2]), abs(dz - obj[3])))
        sig = (sid, round(dx, 2), round(dz, 2), round(dy, 2), tag)
        if sig in seen_coords:
            continue
        seen_coords.add(sig)
        merged_list.append([oidx if oidx else seq_i, sid, dx, dz, dy, eid, tag])
    # A legacy name-based export can map 10179 to 10173. When every shared
    # indexed object disagrees with the table, do not splice two boards together.
    if offsets and min(offsets) > 0.15:
        raise ValueError(f'Playable {entry["id"]} has no matching indexed positions, check its asset path')
    for o in entry.get('objects', ()):
        sig = (int(o[1]), round(float(o[2]), 2), round(float(o[3]), 2), round(float(o[4]), 2), '')
        if not any(m[1] == sig[0] and abs(m[2] - sig[1]) <= 0.15 and abs(m[3] - sig[2]) <= 0.15 for m in merged_list):
            eid_val = int(o[5]) if len(o) > 5 else 0
            merged_list.append([int(o[0]), int(o[1]), float(o[2]), float(o[3]), float(o[4]), eid_val, ''])
    entry['objects'] = merged_list
    entry.update(params)


def extract(tables_dir: Path = DATA_ROOT, rich_data: dict | None = None, existing_path: Path = OUT_PATH) -> dict:
    rich_by_id = _index_playables((rich_data or {}).get('playables', {}))
    prev_by_id: dict[int, dict] = {}
    prev_payload: dict = {}
    # A partial import must retain the other boards' tags, music and embedded puzzles.
    if existing_path and Path(existing_path).exists():
        prev_payload = json.loads(Path(existing_path).read_text(encoding='utf-8'))
        for rows in prev_payload.get('planes', {}).values():
            for row in rows:
                prev_by_id[int(row['id'])] = row

    pl_map = {
        int(r['id']): r
        for r in json.loads((tables_dir / 'playable.json').read_text(encoding='utf-8'))['rows']
    }
    pt_map = {
        int(r['id']): r
        for r in json.loads((tables_dir / 'playable_type.json').read_text(encoding='utf-8'))['rows']
    }
    sp_map = {
        int(r['id']): r
        for r in json.loads((tables_dir / 'world_spawner.json').read_text(encoding='utf-8'))['rows']
    }
    po_by_pl: dict[int, list[dict]] = defaultdict(list)
    for r in json.loads((tables_dir / 'playable_object.json').read_text(encoding='utf-8'))['rows']:
        po_by_pl[int(r['playableId'])].append(r)

    wa_rows = json.loads((tables_dir / 'world_area.json').read_text(encoding='utf-8'))['rows']
    wa_to_reg: dict[int, int] = {}
    for r in wa_rows:
        aid = int(r['id'])
        ma = int(r.get('mainArea', 0) or 0)
        if aid in MapRegion.instances:
            wa_to_reg[aid] = aid
        elif ma in MapRegion.instances:
            wa_to_reg[aid] = ma

    planes: dict[str, list[dict]] = {'100000': [], '101000': []}
    type_counts: dict[str, dict[str, int]] = {}

    for scene, plane in SCENE_TO_PLANE.items():
        wm_rows = json.loads((tables_dir / f'worldmap_{scene}.json').read_text(encoding='utf-8'))['rows']
        for r in wm_rows:
            sp_row = sp_map.get(int(r.get('spawnerId', 0) or 0), {})
            if int(sp_row.get('objectType', 0) or 0) != 101:
                continue
            pid = int(r.get('expandId', 0) or 0)
            pl = pl_map.get(pid)
            if not pl:
                continue
            status_rew = str(pl.get('statusReward', '') or '')
            step_rew = str(pl.get('stepRewards', '') or '')
            scores = _parse_scores(pl.get('playScore', ''))
            # Only keep exploration-relevant challenges (reward-bearing or 3-star scored)
            if not (status_rew or step_rew or scores):
                continue
            try:
                x, z, y = _parse_pos(r['position'])
            except ValueError:
                continue
            aids = [int(a) for a in str(r.get('worldAreaIds', '') or '').split('|') if a.isdigit()]
            reg_id = next((wa_to_reg[a] for a in aids if a in wa_to_reg), 0)
            if reg_id == 0:
                continue
            ptype = int(pl.get('type', 0) or 0)
            pt = pt_map.get(ptype, {})
            entry = {
                'id': pid,
                'wm_id': int(r['id']),
                'type': ptype,
                'region': reg_id,
                'pos': [x, z, y],
                'scores': scores,
                'reward': status_rew or step_rew,
                'appear': str(r.get('appearCond', '') or ''),
                'flags': [
                    int(pt.get('isForbidFly', 0) or 0),
                    int(pt.get('isForbidMount', 0) or 0),
                    int(pt.get('canRestart', 0) or 0),
                    round(float(pl.get('range', 0.0) or 0.0), 1),
                    round(float(pl.get('aoiRange', 0.0) or 0.0), 1),
                ],
                'objects': _parse_objects(pl, po_by_pl.get(pid, [])),
            }
            if pid in rich_by_id:
                _merge_monobehaviour(entry, rich_by_id[pid])
            elif pid in prev_by_id:
                prev_row = prev_by_id[pid]
                for pkey in ('str_param', 'flt_param', 'int_param'):
                    if prev_row.get(pkey):
                        entry[pkey] = prev_row[pkey]
                if prev_row.get('objects') and any(len(o) > 6 and o[6] for o in prev_row['objects']):
                    entry['objects'] = prev_row['objects']
            planes[str(plane)].append(entry)
            tc = type_counts.setdefault(str(ptype), {'total': 0, 'scored': 0, '100000': 0, '101000': 0})
            tc['total'] += 1
            tc[str(plane)] += 1
            if scores:
                tc['scored'] += 1

    for rows in planes.values():
        rows.sort(key=lambda item: (item['type'], item['region'], item['id']))

    out = {
        'object_columns': ['idx', 'spawner', 'dx', 'dz', 'dy', 'expand_id', 'tag'],
        'flag_columns': ['forbid_fly', 'forbid_mount', 'can_restart', 'range', 'aoi'],
        'type_summary': {k: type_counts[k] for k in sorted(type_counts, key=int)},
        'planes': planes,
    }
    if rich_data and rich_data.get('music'):
        out['music'] = rich_data['music']
    elif prev_payload.get('music'):
        out['music'] = prev_payload['music']
    if rich_data and rich_data.get('child_playables'):
        out['child_playables'] = rich_data['child_playables']
    elif prev_payload.get('child_playables'):
        out['child_playables'] = prev_payload['child_playables']
    return out


def extract_exploration(catalogue: dict, tables_dir: Path = DATA_ROOT) -> dict:
    """Find reward-only encounters without removing them from the playable catalogue.

    The non-story encounters offering 星识经验 match the 探索挑战 denominator in all nine regions.
    This is an observed correlation, not an explicit field of RegionAreaPlayAbleTimes (13126).
    Only exclude known IDs with fully resolved status rewards. Leave unfamiliar rewards eligible.
    """
    groups = set()
    experience = set()
    for row in json.loads((tables_dir / 'drop.json').read_text(encoding='utf-8'))['rows']:
        group = int(row['dropId'])
        groups.add(group)
        # reward_type 10 (currency), currency 10 (星识经验).
        if int(row['type']) == 10 and int(row['itemId']) == 10 and row['maxValue'] > 0:
            experience.add(group)

    rewards = {int(r['id']): str(r.get('statusReward') or '').strip()
               for r in json.loads((tables_dir / 'playable.json').read_text(encoding='utf-8'))['rows']}
    extra = defaultdict(list)
    for rows in catalogue['planes'].values():
        for row in rows:
            pid = int(row['id'])
            reward = rewards.get(pid, '')
            if not reward or reward != row['reward']:
                continue
            parts = reward.split('|')
            if all(p.isdigit() and int(p) in groups and int(p) not in experience for p in parts):
                extra[int(row['type'])].append(pid)
    return {'extra_by_type': {str(t): sorted(extra[t]) for t in sorted(extra)}}


def main():
    payload = extract()
    exploration = extract_exploration(payload)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    for path, data in ((OUT_PATH, payload), (EXPLORATION_PATH, exploration)):
        text = json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n'
        if not path.exists() or path.read_text(encoding='utf-8') != text:
            path.write_text(text, encoding='utf-8')
    scored_total = sum(v['scored'] for v in payload['type_summary'].values())
    all_total = sum(v['total'] for v in payload['type_summary'].values())
    print(
        f'Wrote {OUT_PATH} ({OUT_PATH.stat().st_size // 1024} KB): '
        f'total={all_total}, scored_3star={scored_total}, '
        f'planes={{100000: {len(payload["planes"]["100000"])}, 101000: {len(payload["planes"]["101000"])}}}, '
        f'types={len(payload["type_summary"])}'
    )
    print(f'{EXPLORATION_PATH}: {sum(map(len, exploration["extra_by_type"].values()))} extra encounters')


if __name__ == '__main__':
    main()
