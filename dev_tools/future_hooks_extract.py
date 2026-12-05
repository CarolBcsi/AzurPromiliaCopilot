"""
Distill Day-1 Fishing & Rogue hook data from ``tables-3325092/tables/`` into
``assets/future/hooks_data.json`` so packaged APC builds ship ready-to-activate
profiles (90 ``fish_qte`` rows, 77 ``fish_group`` rows, 76 ``fish_event_group`` rows,
plus dormant ``fish_*`` / ``rogue_*`` table schemas) with zero runtime dependency on
``AzurPromiliaData``.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / 'assets' / 'future' / 'hooks_data.json'
DEFAULT_TABLES = Path('/root/AzurPromiliaData/output/tables-3325092/tables')

SCHEMA_TABLES = (
    'fish',
    'fish_bait',
    'fish_event',
    'fish_event_group',
    'fish_group',
    'fish_pond',
    'fish_qte',
    'fish_rod',
    'fish_rod_buff',
    'newrogue_activity',
    'newrogue_carp',
    'newrogue_dragon',
    'rogue_activity',
    'rogue_activity_difficulty',
    'rogue_carp',
    'rogue_dragon',
    'rogue_emergencies_gather',
    'rogue_emergencies_origin',
    'rogue_gather_graph',
    'rogue_graph',
    'rogue_graph_node',
    'rogue_npc',
    'rogue_reward',
    'rogue_roomsubtype',
    'rogue_skill_tree',
    'rogue_transfer',
    'rogue_turn',
)


def _load_table(tables_dir: Path, name: str) -> dict[str, Any]:
    with open(tables_dir / f'{name}.json', encoding='utf-8') as f:
        return json.load(f)


def build_future_dataset(tables_dir: Path) -> dict[str, Any]:
    qte_tbl = _load_table(tables_dir, 'fish_qte')
    fish_qte: list[dict[str, Any]] = []
    for row in sorted(qte_tbl['rows'], key=lambda r: (int(r['teamId']), int(r['order']), int(r['id']))):
        raw_coord = str(row.get('coordinate') or '0|0')
        x_str, _, y_str = raw_coord.partition('|')
        fish_qte.append({
            'id': int(row['id']),
            'team_id': int(row['teamId']),
            'order': int(row['order']),
            'x': int(x_str) if x_str.lstrip('-').isdigit() else 0,
            'y': int(y_str) if y_str.lstrip('-').isdigit() else 0,
            'disappear_ms': int(row['disappear']),
            'interval_ms': int(row['interval']),
        })

    grp_tbl = _load_table(tables_dir, 'fish_group')
    fish_groups: list[dict[str, Any]] = []
    for row in sorted(grp_tbl['rows'], key=lambda r: (int(r['fishGroup']), int(r['id']))):
        fish_groups.append({
            'id': int(row['id']),
            'group_id': int(row['fishGroup']),
            'fish_id': int(row['fishId']),
            'weight': int(row['weight']),
        })

    ev_tbl = _load_table(tables_dir, 'fish_event_group')
    fish_event_groups: list[dict[str, Any]] = []
    for row in sorted(ev_tbl['rows'], key=lambda r: (int(r['teamId']), int(r['id']))):
        fish_event_groups.append({
            'id': int(row['id']),
            'team_id': int(row['teamId']),
            'event_id': int(row['salvagingId']),
            'weight': int(row['weight']),
        })

    schemas: dict[str, list[str]] = {}
    row_counts: dict[str, int] = {}
    for name in SCHEMA_TABLES:
        path = tables_dir / f'{name}.json'
        if not path.exists():
            continue
        tbl = _load_table(tables_dir, name)
        schemas[name] = [str(c['name']) for c in tbl.get('columns', [])]
        row_counts[name] = len(tbl.get('rows', []))

    return {
        'meta': {
            'source': tables_dir.parent.name,
            'counts': {
                'fish_qte': len(fish_qte),
                'fish_groups': len(fish_groups),
                'fish_event_groups': len(fish_event_groups),
                'tracked_schemas': len(schemas),
            },
        },
        'fish_qte': fish_qte,
        'fish_groups': fish_groups,
        'fish_event_groups': fish_event_groups,
        'table_schemas': schemas,
        'table_row_counts': row_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description='Extract compact Day-1 future hook data for APC.')
    parser.add_argument('--tables', type=Path, default=DEFAULT_TABLES)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    dataset = build_future_dataset(args.tables)
    os.makedirs(args.out.parent, exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(dataset, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    print(f'Wrote {args.out} ({args.out.stat().st_size} bytes): {dataset["meta"]["counts"]}')


if __name__ == '__main__':
    main()
