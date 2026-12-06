"""
Loader for extra open-world exploration and respawning harvest coordinates distilled from
AzurPromiliaData (`assets/map/explore_extra.json`):
- `reborn_egg_targets(plane)`: 98 respawning wild Kibo Egg nests (world_reborn_pos groups 1501 & 1502)
- `reborn_chest_targets(plane)`: 97 daily-respawning Silver Chest / Mimic spots (groups 1007..1012, 1020..1023)
- `scenic_targets(plane)`: 18 Scenic Photo Points (`景观点`, explore.json exploreType=4)
- `facility_targets(plane)`: 35 World Exploration Facilities (`建造增效设施`, explore.json exploreType=2)
- `puzzle_spawner_meta(spawner_id)`: element attribute & blueprint metadata for map puzzles
"""
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Optional

from tasks.map.keywords import MapPlane
from tasks.map.route.target import RouteTarget

EXTRA_PATH = Path(__file__).resolve().parents[3] / 'assets' / 'map' / 'explore_extra.json'
# Offset synthetic object IDs for world_reborn_pos entries so they never collide with worldmap_* IDs
REBORN_EGG_ID_BASE = 9_100_000
REBORN_CHEST_ID_BASE = 9_200_000


def _pid(plane) -> int:
    return MapPlane.find(plane).id


@lru_cache(maxsize=1)
def load_explore_extra(path: Path = EXTRA_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def reborn_egg_targets(plane) -> list[RouteTarget]:
    """
    Respawning wild Kibo Egg spawn nests on `plane` from `world_reborn_pos.json`
    (Group 1501: 51 spots on 新芽山谷, 20 active per 3-day cycle; Group 1502: 47 spots on 弗利斯城邦, 30 active).
    Uses `reborn='1|252000'` (70 h cooldown matching world_spawner 550001) so picked spots rest cleanly.
    """
    pid = _pid(plane)
    rows = load_explore_extra().get('reborn_eggs', {}).get(str(pid), ())
    out = []
    for x, z, y, rid, gid in rows:
        out.append(RouteTarget(
            position=(float(x), float(z)),
            kind='kibo_egg',
            object_id=REBORN_EGG_ID_BASE + int(rid),
            spawner=550001 if pid == 100000 else 550018,
            plane=pid,
            height=float(y),
            region=int(gid),
            reborn='1|252000',
        ))
    return out


def snap_egg_height(plane, position: tuple[float, float], radius: float = 15.0) -> float:
    """
    Match a dynamic bigmap Kibo Egg marker `(x, z)` to its nearest known 3D nest height `y`
    in `reborn_eggs`, returning `0.0` when no known nest lies within `radius` metres.
    """
    pid = _pid(plane)
    rows = load_explore_extra().get('reborn_eggs', {}).get(str(pid), ())
    best_d = radius
    best_y = 0.0
    for x, z, y, _rid, _gid in rows:
        d = math.hypot(position[0] - x, position[1] - z)
        if d <= best_d:
            best_d = d
            best_y = float(y)
    return best_y


def reborn_chest_targets(plane) -> list[RouteTarget]:
    """
    Daily-respawning Silver Chest / Mimic spots on `plane` (`world_reborn_pos.json`
    groups 1007..1012, 1020..1023; `reborn='2'` daily 04:00 reset).
    """
    pid = _pid(plane)
    rows = load_explore_extra().get('reborn_chests', {}).get(str(pid), ())
    out = []
    for x, z, y, rid, gid in rows:
        out.append(RouteTarget(
            position=(float(x), float(z)),
            kind='chest',
            object_id=REBORN_CHEST_ID_BASE + int(rid),
            spawner=50060 if pid != 101000 else 50062,
            plane=pid,
            height=float(y),
            region=int(gid),
            reborn='2',
        ))
    return out


def scenic_targets(plane) -> list[RouteTarget]:
    """
    Scenic Photo Points (`景观点`, explore.json exploreType=4, 10 EXP each):
    10 on 新芽山谷 (100000) and 8 on 弗利斯城邦 (101000). Never respawn (`reborn=''`).
    """
    pid = _pid(plane)
    rows = load_explore_extra().get('scenic', {}).get(str(pid), ())
    out = []
    for x, z, y, oid, explore_id, area_id in rows:
        out.append(RouteTarget(
            position=(float(x), float(z)),
            kind='scenic',
            object_id=int(oid),
            spawner=6040000,
            plane=pid,
            height=float(y),
            region=int(area_id),
            ref=int(explore_id),
            reborn='',
        ))
    return out


def facility_targets(plane) -> list[RouteTarget]:
    """
    World Exploration Facilities (`建造增效设施`, explore.json exploreType=2, 15 EXP each):
    19 on 新芽山谷 (100000) and 16 on 弗利斯城邦 (101000). Never respawn (`reborn=''`).
    """
    pid = _pid(plane)
    rows = load_explore_extra().get('facilities', {}).get(str(pid), ())
    out = []
    for x, z, y, oid, explore_id, area_id, spawner_id, _cid, _gid, _mat in rows:
        out.append(RouteTarget(
            position=(float(x), float(z)),
            kind='facility',
            object_id=int(oid),
            spawner=int(spawner_id),
            plane=pid,
            height=float(y),
            region=int(area_id),
            ref=int(explore_id),
            reborn='',
        ))
    return out


def facility_materials(plane, object_id: int) -> list[tuple[int, int]]:
    """
    Return the Lv.1 build/repair material list `[(item_id, count), ...]` for a world facility.
    Only common farmable world materials (wood/stone/ore/fiber); zero premium currency.
    """
    pid = _pid(plane)
    for row in load_explore_extra().get('facilities', {}).get(str(pid), ()):
        if int(row[3]) == int(object_id):
            mat_str = str(row[9] or '')
            out = []
            for part in mat_str.split('|'):
                segs = part.split('#')
                if len(segs) == 3 and segs[1].isdigit() and segs[2].isdigit():
                    out.append((int(segs[1]), int(segs[2])))
            return out
    return []


def puzzle_spawner_meta(spawner_id: int) -> Optional[dict]:
    """
    Look up element & blueprint metadata for a `kibo_puzzle` / `spirit_puzzle` / `creature_puzzle` / `repair`
    spawner ID (returns dict with `kind`, `name`, `blueprint`, `element_id`, `element`, or None).
    """
    return load_explore_extra().get('puzzle_spawners', {}).get(str(int(spawner_id)))
