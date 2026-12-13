"""
Targeted continuous species farm ("杀蝶 / 刷因子") & KiboPlanner catch queue runner.

Supports:
- Resolving a target species by name / ID / keyword and expanding its evolution family (`petGroup`)
  when `FarmFamily=True` (e.g., `森彩灵蝶 500185` -> `小浮蝶 500043 -> 浮蝶 500044 -> 幻蝶 500045 -> 森彩灵蝶 500185`).
- Unifying WorldBoss spawns (`reborn='6|60'`, e.g. `1001004 森彩灵蝶`), wild placements (`KiboSource.wild`),
  and fixed enemy camps (`KiboSource.fights`, `reborn='6|600'`) into `FarmSpot`s ordered by shortest
  travel/respawn wait.
- Continuous single-boss or multi-spot farm loop with respawn cooldown tracking, `CardStockRecord` updates,
  automatic `HomeProduce` trigger when cards dip below reserve, and strict shiny/special boss abort guard.
"""
from dataclasses import dataclass
from datetime import datetime
import math
import time

from alasio.logger import logger
from module.config.config_file import ConfigFile

from tasks.combat.boss_catch import boss_card_choice, is_boss_catchable
from tasks.kibo.hunt import HUNT_PLANES, fogged_regions, route_metres, spots, usable_landings
from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.target import SPOT_LINK, group_spots, spot_target
from tasks.map.keywords import MapRegion, Teleport
from tasks.map.route.record import DAILY_RESET_HOUR, SERVER_TZ
from tasks.map.route.target import RouteTarget, select_targets
from tasks.world.keywords import WorldBoss

# Multi-stage evolution families (`pet_group` from client table `pet.json`, 69 lines).
# Kept here so `tasks/kibo/keywords/*` does not need regeneration.
EVOLUTION_FAMILIES = (
    (500258, 500259, 500260),
    (500244, 500245, 500246),
    (500261, 500262, 500263),
    (500023, 500024),
    (500817, 500818),
    (500896, 500897),
    (500005, 500006, 500007),
    (500126, 500127, 500128),
    (500147, 500148, 500149),
    (500114, 500115, 500116),
    (500002, 500003, 500004),
    (500173, 500174, 500175),
    (500123, 500124, 500125),
    (500046, 500047, 500048),
    (500164, 500165, 500166),
    (500156, 500157, 500158),
    (500064, 500353, 500065),
    (500092, 500001),
    (500133, 500134),
    (500207, 500208, 500209),
    (500365, 500366, 500367),
    (500129, 500130, 500131),
    (500095, 500096),
    (500368, 500369, 500370),
    (500467, 500468),
    (500819, 500820),
    (500357, 500358),
    (500037, 500038, 500039),
    (500020, 500021, 500022),
    (500469, 500470),
    (500605, 500606),
    (500815, 500816),
    (500247, 500248, 500249),
    (500135, 500137),
    (500083, 500084, 500085),
    (500051, 500052, 500053),
    (500138, 500139, 500140),
    (500713, 500714, 500715),
    (500066, 500067, 500068),
    (500117, 500118),
    (500354, 500355),
    (500179, 500180, 500181),
    (500557, 500558),
    (500214, 500215, 500216),
    (500599, 500600, 500601),
    (500211, 500212),
    (500097, 500098),
    (500932, 500933),
    (500186, 500187),
    (500419, 500420, 500421),
    (500254, 500255, 500256),
    (500057, 500025, 500231),
    (500812, 500813, 500814),
    (500516, 500517, 500518),
    (500293, 500294, 500295),
    (500319, 500320, 500321),
    (500040, 500041, 500042),
    (500576, 500082),
    (500167, 500168),
    (500043, 500044, 500045, 500185),
    (500573, 500574, 500575, 500360),
    (500069, 500070),
    (500079, 500080, 500081),
    (500609, 500610, 500611),
    (500054, 500055, 500056),
    (500304, 500305, 500306),
    (500110, 500111, 500026),
    (500764, 500765, 500766),
    (500297, 500298),
)
_FAMILY_BY_SPECIES = {sid: group for group in EVOLUTION_FAMILIES for sid in group}

# Seconds of fixed fight camp respawn (`spawnerReborn='6|600'`) and wild spot retry pause
FIGHT_REBORN_SECONDS = 600
WILD_RETRY_SECONDS = 300
# Maximum seconds to wait in-place for a boss respawn before ending the session
MAX_RESPAWN_WAIT = 120.0
# Distance within which we are already standing at a boss spot (skip teleport/long walk)
AT_SPOT_METRES = 18.0
# Tighter arrival tolerance for wild/fight kibo spots so nearby spots (9-15m) are still walked to
AT_WILD_SPOT_METRES = 6.0
# Daily WorldBoss respawn limit per boss (`tables/game.json` BOSS_RESPAWN_LIMIT = 5, reset at 04:00 UTC+8)
BOSS_DAILY_LIMIT = 5
# Skip wild `fight` spots within this distance of any WorldBoss on the same plane (prevents boss aggro without catch_hp)
BOSS_EXCLUSION_METRES = 25.0
# Prefer waiting out a short boss respawn (<= 65 s) rather than thrashing away to wild spots mid-boss-cap
BOSS_WAIT_PREFER_SECONDS = 65.0
# Merge co-located `fight` camps across evolution stages within this radius (m) into one stop
FIGHT_MERGE_METRES = 12.0
# Story-only / uncatchable (`groupType=1`, `uncatchableType=2`) `world_enemy_group` IDs present in `KiboSource.fights`
# (`476`: 500185 森彩灵蝶 story; `523`: 500185 森彩灵蝶 & 500360 怯影之翼 story)
UNCATCHABLE_STORY_FIGHT_GROUPS = frozenset({476, 523})
# Catchable species with `behaviorType == 2` in `pet.json` (55 species, incl. 小浮蝶/浮蝶/幻蝶):
# their world nameplates show `[Lv.N]` + name WITHOUT the cyan round card icon (`KIBO_PLATE_ICON`),
# so `kibo_look()` cannot spot them by plate icon and they are caught directly via Star-link sweep.
PLATELESS_SPECIES = frozenset({
    500002, 500003, 500004, 500005, 500006, 500007, 500023, 500043, 500044, 500045,
    500046, 500047, 500048, 500054, 500079, 500114, 500115, 500116, 500123, 500124,
    500125, 500126, 500127, 500128, 500147, 500148, 500149, 500164, 500165, 500166,
    500173, 500174, 500175, 500220, 500247, 500248, 500249, 500297, 500304, 500305,
    500313, 500319, 500320, 500357, 500365, 500366, 500368, 500371, 500544, 500573,
    500605, 500748, 500764, 500817, 500819,
})


def server_date_key(now=None):
    """
    CN server date key (`'YYYY-MM-DD'`), resetting daily at 04:00 UTC+8.
    """
    ts = time.time() if now is None else float(now)
    shifted = datetime.fromtimestamp(ts - DAILY_RESET_HOUR * 3600, SERVER_TZ)
    return shifted.strftime('%Y-%m-%d')


class BossDailyRecord:
    """
    Persistent per-config daily WorldBoss clear/catch counter (`config/<name>.boss_daily.json`),
    keyed by CN server date resetting at 04:00 UTC+8 (`BOSS_DAILY_LIMIT = 5`).
    """

    def __init__(self, file, readonly=False, now=None):
        self.file = file
        self.readonly = readonly
        data = file.load() if (not readonly and file.exists()) else {}
        self.date = str(data.get('date') or '')
        self.counts = {}
        for k, v in (data.get('counts') or {}).items():
            try:
                self.counts[int(k)] = max(int(v), 0)
            except (TypeError, ValueError):
                continue
        self._sync_day(now=now)

    @classmethod
    def for_config(cls, config, folder=None, now=None):
        readonly = folder is None and bool(getattr(config, 'is_template_config', False))
        return cls(ConfigFile(config, 'boss_daily', folder=folder), readonly=readonly, now=now)

    def _sync_day(self, now=None):
        today = server_date_key(now)
        if self.date != today:
            self.date = today
            self.counts = {}

    def count(self, boss_id, now=None):
        self._sync_day(now=now)
        return self.counts.get(int(boss_id), 0)

    def remaining(self, boss_id, limit=BOSS_DAILY_LIMIT, now=None):
        return max(0, int(limit) - self.count(boss_id, now=now))

    def is_exhausted(self, boss_id, limit=BOSS_DAILY_LIMIT, now=None):
        return self.count(boss_id, now=now) >= int(limit)

    def add(self, boss_id, delta=1, now=None):
        self._sync_day(now=now)
        bid = int(boss_id)
        self.counts[bid] = self.counts.get(bid, 0) + max(int(delta), 0)
        return self.counts[bid]

    def mark_exhausted(self, boss_id, limit=BOSS_DAILY_LIMIT, now=None):
        self._sync_day(now=now)
        bid = int(boss_id)
        self.counts[bid] = max(self.counts.get(bid, 0), int(limit))
        return self.counts[bid]

    def save(self):
        if self.readonly:
            return
        self.file.save({
            'date': self.date,
            'counts': {str(k): v for k, v in sorted(self.counts.items())},
        })


def parse_reborn_seconds(reborn):
    """
    Parse `spawnerReborn` rule (e.g. `'6|60'` -> 60, `'1|600'` -> 600). Returns 0 if daily/none.
    """
    parts = [p for p in str(reborn or '').split('|') if p]
    if len(parts) >= 2 and parts[0] in ('1', '6') and parts[1].isdigit():
        return int(parts[1])
    return 0


def resolve_species(spec):
    """
    Resolve a `KiboSpecies` from an instance, integer id, `'KiboSpecies_500185'`, or CN/EN/JP name.
    Returns None if empty or unrecognized.
    """
    if isinstance(spec, KiboSpecies):
        return spec
    if spec is None:
        return None
    text = str(spec).strip()
    if not text or text.lower() in ('none', '_none', 'any'):
        return None
    if text.isdigit():
        found = KiboSpecies.instances.get(int(text))
        if found is not None:
            return found
    found = KiboSpecies.find_or_none(text)
    if found is not None:
        return found
    # Also try WorldBoss name -> pet species (e.g. '幻域兽·柯瑞夏' -> 500537)
    boss = WorldBoss.find_or_none(text)
    if boss is not None and boss.pet:
        return KiboSpecies.instances.get(boss.pet)
    return None


def farm_species_options():
    """
    Catchable Kibo species with at least one boss, wild, or fight farm spot in
    `KiboSource` or catchable `WorldBoss`.

    Returns:
        list[KiboSpecies]: Catchable WorldBoss species first, then by rarity desc, evolution family, id
    """
    boss_pets = {boss.pet for boss in WorldBoss.all() if is_boss_catchable(boss) and boss.pet}
    ids = set()
    for src in KiboSource.instances.values():
        sp = KiboSpecies.instances.get(src.id)
        if not (sp and sp.catchable and sp.cn):
            continue
        has_catchable_boss = any(
            bid in WorldBoss.instances and is_boss_catchable(WorldBoss.instances[bid])
            for bid in src.bosses
        )
        if src.wild or src.fights or has_catchable_boss:
            ids.add(sp.id)
    for sid in boss_pets:
        sp = KiboSpecies.instances.get(sid)
        if sp and sp.catchable and sp.cn:
            ids.add(sp.id)
    return sorted(
        (KiboSpecies.instances[sid] for sid in ids),
        key=lambda s: (0 if s.id in boss_pets else 1, -s.rarity, s.pet_group or 9999, s.id),
    )


def species_family(spec, include_family=True):
    """
    Resolve catchable `KiboSpecies` for `spec`, expanding its full `petGroup` evolution family
    when `include_family=True`.

    Args:
        spec: KiboSpecies, int id, keyword name, or CN/EN/JP name
        include_family (bool): True to resolve the whole evolution line (`petGroup`)

    Returns:
        tuple[KiboSpecies, ...]:
    """
    sp = resolve_species(spec)
    if sp is None:
        return ()
    if not include_family:
        return (sp,) if sp.catchable else ()
    group = _FAMILY_BY_SPECIES.get(sp.id, (sp.id,))
    out = []
    for sid in group:
        member = KiboSpecies.instances.get(sid)
        if member is not None and member.catchable:
            out.append(member)
    return tuple(out)


@dataclass
class FarmSpot:
    """One catchable spawn spot for targeted species farming."""
    key: str
    kind: str  # 'boss' | 'wild' | 'fight'
    species: KiboSpecies
    plane: int
    position: tuple
    reborn_seconds: int = 0
    boss: WorldBoss = None
    target: RouteTarget = None
    teleport: Teleport = None
    metres: float = 0.
    detail: str = ''

    @property
    def travel_seconds(self):
        return self.metres / 6.0 + 20.0


def _region_id(plane, x, z):
    region = MapRegion.at(plane, x, z)
    return region.id if region else 0


def _nearest_landing(plane, position, landings, walker):
    candidates = sorted(
        landings.get(plane, ()),
        key=lambda t: math.hypot(t.landing[0] - position[0], t.landing[1] - position[1]),
    )[:2]
    best_tp, best_m = None, math.inf
    for tp in candidates:
        m = walker(plane, tuple(tp.landing[:2]), tuple(position[:2]))
        if m < best_m:
            best_tp, best_m = tp, m
    return best_tp, best_m


def resolve_farm_spots(
    species_spec,
    include_family=True,
    method='auto',
    teleports=None,
    locked=(),
    planes=HUNT_PLANES,
    walker=None,
    boss_id=0,
):
    """
    Resolve all reachable farm spots for `species_spec`, ordered by shortest travel distance.

    Args:
        species_spec: Target species name, ID, or `KiboSpecies`
        include_family (bool): Expand evolution family (`petGroup`) when True
        method (str): `'auto'` (boss + wild + fight), `'boss_only'`, or `'wild_only'`
        teleports (iterable[Teleport] | None): Defaults to `Teleport.instances.values()`
        locked (iterable[Teleport | int]): Locked teleports (including fogged star nodes)
        planes (tuple[int, ...]): Open-world planes to farm
        walker (callable | None): `(plane, a, b) -> metres` (defaults to `route_metres`)
        boss_id (int): Optional specific `WorldBoss.id` filter

    Returns:
        list[FarmSpot]:
    """
    method = 'auto' if method == 'all' else method
    if method not in ('auto', 'boss_only', 'wild_only'):
        raise ValueError(f'Unknown FarmMethod: {method}')

    species_list = species_family(species_spec, include_family=include_family)
    if not species_list and not boss_id:
        return []
    species_ids = {sp.id for sp in species_list}

    all_teleports = list(Teleport.instances.values()) if teleports is None else list(teleports)
    landings = usable_landings(all_teleports, locked, planes)
    fog = fogged_regions(all_teleports, locked)
    walker = walker or route_metres

    found = []

    if method in ('auto', 'boss_only'):
        for boss in WorldBoss.all():
            if not is_boss_catchable(boss):
                continue
            if boss_id and boss.id != boss_id:
                continue
            if not boss_id and boss.pet not in species_ids:
                continue
            if boss.plane_id not in landings:
                continue
            if _region_id(boss.plane_id, *boss.position[:2]) in fog:
                continue
            targets = select_targets(boss.plane_id, bosses=[boss.name])
            target = targets[0] if targets else RouteTarget(
                position=tuple(boss.position[:2]),
                kind='boss',
                object_id=0,
                spawner=0,
                plane=boss.plane_id,
                region=boss.region_id,
                ref=boss.enemy_group,
                reborn=boss.reborn,
                appear=boss.appear,
            )
            tp, metres = _nearest_landing(boss.plane_id, target.position, landings, walker)
            if tp is None or not math.isfinite(metres):
                continue
            sp_kw = KiboSpecies.instances.get(boss.pet) or species_list[0]
            reborn_s = parse_reborn_seconds(boss.reborn) or 60
            found.append(FarmSpot(
                key=f'boss:{boss.id}',
                kind='boss',
                species=sp_kw,
                plane=boss.plane_id,
                position=tuple(target.position[:2]),
                reborn_seconds=reborn_s,
                boss=boss,
                target=target,
                teleport=tp,
                metres=round(metres, 1),
                detail=f'WorldBoss {boss.cn} ({boss.id})',
            ))

    if method in ('auto', 'wild_only'):
        for sp in species_list:
            src = KiboSource.instances.get(sp.id)
            if src is None:
                continue
            # Wild placements from objects.json (grouped by 20 m radius), fallback to KiboSource.wild
            by_plane = {}
            for plane in planes:
                if plane not in landings:
                    continue
                objs = [t for t in select_targets(plane, species=[sp]) if _region_id(plane, *t.position) not in fog]
                if objs:
                    by_plane[plane] = [spot_target(g) for g in group_spots(objs, link=SPOT_LINK)]
            if not by_plane and src.wild:
                raw_plane = {}
                for plane, x, z in src.wild:
                    if plane in landings and _region_id(plane, x, z) not in fog:
                        raw_plane.setdefault(plane, []).append((x, z))
                for plane, pts in raw_plane.items():
                    targets = []
                    for mid, cnt in spots(pts, link=SPOT_LINK):
                        pos = (round(mid[0], 1), round(mid[1], 1))
                        targets.append(RouteTarget(
                            position=pos,
                            kind='kibo',
                            object_id=0,
                            spawner=0,
                            plane=plane,
                            region=_region_id(plane, *pos),
                            item_id=cnt,
                            ref=sp.id,
                        ))
                    by_plane[plane] = targets

            for plane, targets in by_plane.items():
                for target in targets:
                    tp, metres = _nearest_landing(plane, target.position, landings, walker)
                    if tp is None or not math.isfinite(metres):
                        continue
                    found.append(FarmSpot(
                        key=f'wild:{sp.id}:{target.key}',
                        kind='wild',
                        species=sp,
                        plane=plane,
                        position=tuple(target.position[:2]),
                        reborn_seconds=WILD_RETRY_SECONDS,
                        target=target,
                        teleport=tp,
                        metres=round(metres, 1),
                        detail=f'Wild {sp.cn}',
                    ))

            # Fixed / enemy camps from KiboSource.fights (e.g. enemy_fixed 10-minute respawn).
            # Exclude WorldBoss duplicates (`f[3] == 'boss'`), story/uncatchable groups, and any camp
            # within `BOSS_EXCLUSION_METRES` of a WorldBoss on the same plane.
            if src.fights:
                boss_positions = [(b.plane_id, tuple(b.position[:2])) for b in WorldBoss.all()]

                def _near_world_boss(plane_id, pt):
                    return any(
                        bp == plane_id and math.hypot(pt[0] - bx, pt[1] - bz) <= BOSS_EXCLUSION_METRES
                        for bp, (bx, bz) in boss_positions
                    )

                f_by_plane = {}
                for f in src.fights:
                    if len(f) >= 4 and f[3] == 'boss':
                        continue
                    if len(f) >= 5 and f[4] in UNCATCHABLE_STORY_FIGHT_GROUPS:
                        continue
                    plane, x, z = f[0], f[1], f[2]
                    if _near_world_boss(plane, (x, z)):
                        continue
                    if plane in landings and _region_id(plane, x, z) not in fog:
                        f_by_plane.setdefault(plane, []).append((x, z))
                for plane, pts in f_by_plane.items():
                    for mid, cnt in spots(pts, link=SPOT_LINK):
                        pos = (round(mid[0], 1), round(mid[1], 1))
                        if _near_world_boss(plane, pos):
                            continue
                        tp, metres = _nearest_landing(plane, pos, landings, walker)
                        if tp is None or not math.isfinite(metres):
                            continue
                        target = RouteTarget(
                            position=pos,
                            kind='fight',
                            object_id=0,
                            spawner=0,
                            plane=plane,
                            region=_region_id(plane, *pos),
                            item_id=cnt,
                            ref=sp.id,
                            reborn=f'6|{FIGHT_REBORN_SECONDS}',
                        )
                        found.append(FarmSpot(
                            key=f'fight:{sp.id}:{plane}:{pos[0]:.0f},{pos[1]:.0f}',
                            kind='fight',
                            species=sp,
                            plane=plane,
                            position=pos,
                            reborn_seconds=FIGHT_REBORN_SECONDS,
                            target=target,
                            teleport=tp,
                            metres=round(metres, 1),
                            detail=f'Fight {sp.cn} ({cnt})',
                        ))

    # Merge co-located `fight` spots sharing identical/overlapping camp coords across evolution stages
    # (e.g. mixed camps 5308/5309 spawning 小浮蝶 + 浮蝶 + 幻蝶 at the exact same point) into one stop.
    merged = []
    fight_buckets = []
    for s in found:
        if s.kind != 'fight':
            merged.append(s)
            continue
        matched = None
        for bucket in fight_buckets:
            rep = bucket[0]
            if rep.plane == s.plane and math.hypot(rep.position[0] - s.position[0],
                                                   rep.position[1] - s.position[1]) <= FIGHT_MERGE_METRES:
                matched = bucket
                break
        if matched is None:
            fight_buckets.append([s])
        else:
            matched.append(s)
    for bucket in fight_buckets:
        if len(bucket) == 1:
            merged.append(bucket[0])
            continue
        rep = bucket[0]
        total_cnt = sum(max(int(getattr(b.target, 'item_id', 1) or 1), 1) for b in bucket)
        names = '/'.join(dict.fromkeys(b.species.cn for b in bucket if b.species is not None))
        rep.target = RouteTarget(
            position=rep.position,
            kind='fight',
            object_id=0,
            spawner=0,
            plane=rep.plane,
            region=rep.target.region if rep.target else 0,
            item_id=total_cnt,
            ref=rep.species.id if rep.species else 0,
            reborn=f'6|{FIGHT_REBORN_SECONDS}',
        )
        rep.detail = f'Fight {names} ({total_cnt})'
        merged.append(rep)

    # Prefer deterministic spawns first: boss -> enemy_fixed fight camps -> probabilistic wild habitats
    merged.sort(key=lambda s: (0 if s.kind == 'boss' else (1 if s.kind == 'fight' else 2), s.metres, s.key))
    return merged


def select_next_farm_spot(spots_list, cooldowns, now, blocked=(), current_plane=0, current_pos=None):
    """
    Pick the next best `FarmSpot`.

    Ordering:
    0. Ready WorldBoss spots (`wait == 0`), preferring `current_plane` and shortest travel.
    1. Unblocked WorldBoss spots respawning soon (`wait <= BOSS_WAIT_PREFER_SECONDS`) so a boss
       with remaining daily quota finishes cleanly without thrashing across maps.
    2. Ready wild/fight spots (`wait == 0`), preferring `current_plane` and shortest effective
       distance from `current_pos` to sweep nearby spots cleanly without map ping-ponging.
    3. Remaining spots on longer cooldown, ordered by `wait + effective_travel`.

    Returns:
        tuple[FarmSpot | None, float]: `(spot, wait_seconds)`
    """
    active = [s for s in spots_list if s.key not in blocked]
    if not active:
        return None, 0.0

    def eff_distance(spot):
        if current_plane and spot.plane == current_plane and current_pos is not None:
            direct = math.hypot(current_pos[0] - spot.position[0], current_pos[1] - spot.position[1])
            # Direct run vs teleport (~20 s ≈ 120 m at 6 m/s) + walk from landing
            return min(direct, spot.metres + 120.0)
        return spot.metres

    def eff_travel(spot):
        if current_plane and spot.plane == current_plane and current_pos is not None:
            direct = math.hypot(current_pos[0] - spot.position[0], current_pos[1] - spot.position[1])
            if direct <= AT_SPOT_METRES:
                return 0.0
            return min(direct / 6.0, spot.travel_seconds)
        return spot.travel_seconds

    def rank(spot):
        wait = max(0.0, cooldowns.get(spot.key, 0.0) - now)
        plane_pen = 0 if (not current_plane or spot.plane == current_plane) else 1
        # Deterministic enemy_fixed camps (`fight`) precede daily-rotated probabilistic habitats (`wild`)
        kind_bias = 0 if spot.kind == 'boss' else (1 if spot.kind == 'fight' else 2)
        dist = eff_distance(spot)
        if spot.kind == 'boss':
            if wait <= 0:
                return (0, plane_pen, dist, spot.key)
            if wait <= BOSS_WAIT_PREFER_SECONDS:
                return (1, wait + eff_travel(spot), plane_pen, dist, spot.key)
        if wait <= 0:
            return (2, plane_pen, kind_bias, dist, spot.key)
        return (3, wait + eff_travel(spot), kind_bias, dist, spot.key)

    best = min(active, key=rank)
    wait = max(0.0, cooldowns.get(best.key, 0.0) - now)
    return best, wait


def load_planner_catch_queue(config):
    """
    Load `catch_queue` from `config/<name>.kibo_planner.json` if present and valid.

    Returns:
        list[dict]: Normalized queue entries (`species`, `method`, `count`, `family`, `boss_id`)
    """
    if getattr(config, 'is_template_config', False):
        return []
    name = getattr(config, 'config_name', config)
    file = ConfigFile(name, 'kibo_planner')
    if not file.exists():
        return []
    try:
        data = file.load()
    except Exception as e:
        logger.warning(f'Failed to read kibo_planner state: {e}')
        return []
    raw_queue = data.get('catch_queue') if isinstance(data, dict) else None
    if not isinstance(raw_queue, list):
        return []

    out = []
    for entry in raw_queue:
        if not isinstance(entry, dict):
            continue
        species = entry.get('species') or entry.get('species_id') or entry.get('species_name')
        boss_id = int(entry.get('boss_id') or 0)
        if not boss_id and isinstance(entry.get('routes'), list) and entry['routes']:
            first_route = entry['routes'][0]
            if isinstance(first_route, dict) and first_route.get('kind') == 'boss':
                boss_id = int(first_route.get('boss_id') or 0)
        if not species and not boss_id:
            continue
        raw_method = str(entry.get('method') or entry.get('route_source') or entry.get('kind') or 'auto')
        if raw_method in ('boss', 'boss_only'):
            method = 'boss_only'
        elif raw_method in ('wild', 'fight', 'wild_only'):
            method = 'wild_only'
        else:
            method = 'auto'
        count = max(1, int(entry.get('count') or entry.get('need') or entry.get('target_count') or 1))
        goal_kind = entry.get('goal_type') or entry.get('kind') or ''
        family = bool(entry.get('family', raw_method != 'boss_only' and goal_kind in ('factor_farm', 'labour_build')))
        out.append({
            'species': species,
            'method': method,
            'count': count,
            'family': family,
            'boss_id': boss_id,
        })
    return out


class KiboFarmMixin:
    """
    Continuous targeted species farming loop mixed into `KiboCatch`.
    """
    BOSS_FAILURES_IN_ROW = 4
    _farm_target_spot = None
    _farm_boss_engaged = False
    _boss_daily = None
    _farm_card_min_by_plane = None

    def kibo_boss_daily(self, now=None):
        if self._boss_daily is None:
            self._boss_daily = BossDailyRecord.for_config(self.config, now=now)
        return self._boss_daily

    def is_in_fight(self):
        """
        Returns:
            bool: True if open-world combat indicators show the character is actively under attack
        """
        from tasks.combat.boss_catch import boss_hp_ratio
        from tasks.combat.enemy import enemy_bars
        if hasattr(self, 'is_auto_fighting') and self.is_auto_fighting():
            return True
        if hasattr(self, 'is_combo') and self.is_combo():
            return True
        img = getattr(getattr(self, 'device', None), 'image', None)
        if img is not None:
            if boss_hp_ratio(img) is not None:
                return True
            if enemy_bars(img):
                return True
        return False

    def _farm_engaged_target_boss(self):
        spot = self._farm_target_spot
        if spot is None:
            return False
        here = getattr(self.minimap, 'position', None)
        plane = getattr(self.minimap, 'plane', 0)
        if spot.kind == 'boss':
            from tasks.combat.boss_catch import boss_hp_ratio
            if boss_hp_ratio(self.device.image) is not None:
                return True
            return plane == spot.plane and here is not None and math.dist(here, spot.position) <= 45.0
        # For fixed kibo camps (`fight`), do not let FieldWorldGuard kill aggroed target kibos near the camp
        if spot.kind == 'fight':
            return plane == spot.plane and here is not None and math.dist(here, spot.position) <= 22.0
        return False

    def handle_world_combat(self):
        if self._farm_engaged_target_boss():
            logger.info(f'Target {self._farm_target_spot.detail} aggroed during approach, handing off to catch')
            self._farm_boss_engaged = True
            return False
        return super().handle_world_combat()

    def handle_walk_combat(self):
        if self._farm_engaged_target_boss():
            logger.info(f'Target {self._farm_target_spot.detail} aggroed during walk, handing off to catch')
            self._farm_boss_engaged = True
            return False
        return super().handle_walk_combat()

    def farm_is_at_spot(self, spot):
        here = getattr(self.minimap, 'position', None)
        plane = getattr(self.minimap, 'plane', 0)
        tol = AT_SPOT_METRES if spot.kind == 'boss' else AT_WILD_SPOT_METRES
        return plane == spot.plane and here is not None and math.dist(here, spot.position) <= tol

    def farm_reload_spot(self, spot):
        """
        Teleport away to reload the zone around `spot` (e.g. when a WorldBoss did not respawn while waiting
        in place inside its spawn zone).

        Returns:
            bool: True if a reload teleport succeeded
        """
        if not hasattr(self, 'teleport'):
            return False
        tp = spot.teleport
        if tp is not None and math.hypot(
            tp.landing[0] - spot.position[0], tp.landing[1] - spot.position[1]
        ) <= AT_SPOT_METRES:
            tp = None
        if tp is None and hasattr(self, 'world_teleports'):
            candidates = [
                t for t in self.world_teleports(spot.plane)
                if math.hypot(t.landing[0] - spot.position[0], t.landing[1] - spot.position[1]) > AT_SPOT_METRES
            ]
            if candidates:
                tp = min(
                    candidates,
                    key=lambda t: math.hypot(t.landing[0] - spot.position[0], t.landing[1] - spot.position[1]),
                )
        if tp is None:
            tp = spot.teleport
        if tp is None:
            return False
        logger.info(f'Reloading zone for {spot.detail} via teleport {tp.cn}')
        if not self.teleport(tp):
            return False
        if hasattr(self, 'map_init'):
            self.map_init(tp.arrival_plane, tp.landing)
        return True

    def farm_goto_spot(self, spot):
        """
        Navigate to `spot` unless already standing within arrival tolerance on the same map.

        Returns:
            bool: True if arrived at `spot` (or engaged target boss/camp during approach)
        """
        if self.farm_is_at_spot(spot):
            return True
        threshold = 10.0 if spot.kind == 'boss' else self.STOP_THRESHOLD
        height = (
            (getattr(spot.boss, 'height', None) or None)
            if spot.boss is not None
            else (getattr(spot.target, 'height', None) or None)
        )
        self._farm_target_spot = spot if spot.kind in ('boss', 'fight') else None
        self._farm_boss_engaged = False
        try:
            arrived = bool(self.world_goto(spot.plane, spot.position, threshold=threshold, height=height))
            return arrived or self._farm_boss_engaged
        finally:
            self._farm_target_spot = None
            self._farm_boss_engaged = False

    def farm_wild_spot(self, spot, card='cheapest', reserve=5, max_throws=5):
        """
        Catch a wild/camp kibo at `spot`:
        - For plate-less (`behaviorType=2`) species (e.g. `小浮蝶`, `浮蝶`, `幻蝶`) whose world plates lack
          `KIBO_PLATE_ICON`, face any aggroed enemy bar via `FIGHT_LOCKON` and enter Star-link directly
          with a fast 3-row elevated sweep (`wild_fly_sweep`, covering both front and back 180 deg).
        - For passive (`behaviorType=1`) species, look for `KIBO_PLATE_ICON`, approach, and throw card.
        If `spot.kind == 'fight'` and enemies are actively attacking (`refused` + `is_in_fight()`),
        fight/clear via `field_fight`. Never fights on `box_full` or non-combat `refused`.

        Returns:
            str: 'caught', 'no_card', 'card_unreadable', 'box_full', 'none', 'missed', 'refused', 'shiny', 'retreat'
        """
        self.kibo_follower_away()
        plateless = spot.species is not None and spot.species.id in PLATELESS_SPECIES
        min_by_plane = self._farm_card_min_by_plane if isinstance(self._farm_card_min_by_plane, dict) else {}
        min_idx = min_by_plane.get(spot.plane, 0) if card == 'cheapest' else 0

        def _remember_min_idx():
            nonlocal min_idx
            if card == 'cheapest' and isinstance(self._farm_card_min_by_plane, dict):
                min_idx = max(min_idx, int(getattr(self, 'last_card_min_index', 0) or 0))
                self._farm_card_min_by_plane[spot.plane] = min_idx

        def _sweep_plateless():
            from tasks.combat.enemy import enemy_bars
            from tasks.combat.field import FIGHT_LOCKON
            from tasks.kibo.catch import wild_fly_sweep

            if hasattr(self.device, 'screenshot'):
                self.device.screenshot()
            img = getattr(self.device, 'image', None)
            if img is not None and enemy_bars(img) and hasattr(self, 'field_tap'):
                self.field_tap(FIGHT_LOCKON)
            self.kibo_sighted = None
            catch_kwargs = {'sweep': wild_fly_sweep, 'use_plates': False}
            if min_idx > 0:
                catch_kwargs['card_min_index'] = min_idx
            out_res = self.catch(
                card=card,
                reserve=reserve,
                throws=max_throws,
                **catch_kwargs,
            )
            _remember_min_idx()
            if out_res == 'none' and hasattr(self, 'joystick'):
                # Target may be standing/hovering behind the landing heading: turn 180 deg and sweep once more
                self.joystick.camera_turn(180)
                if min_idx > 0:
                    catch_kwargs['card_min_index'] = min_idx
                out_res = self.catch(
                    card=card,
                    reserve=reserve,
                    throws=max_throws,
                    **catch_kwargs,
                )
                _remember_min_idx()
            return out_res

        if plateless:
            res = _sweep_plateless()
        else:
            bearing = self.kibo_look()
            if bearing is None:
                if spot.kind == 'fight' and hasattr(self.device, 'screenshot'):
                    # Hostile `enemy_fixed` camp kibos often aggro with red HP bars instead of passive cyan plate icons
                    res = _sweep_plateless()
                else:
                    return 'none'
            else:
                plate_y = self.kibo_sighted['plate_y'] if self.kibo_sighted else 0
                from tasks.kibo.kibo import KIBO_FAR_Y
                steps = self.kibo_approach(bearing, far=plate_y < KIBO_FAR_Y)
                if self.kibo_sighted is not None:
                    self.kibo_sighted['runs'] = steps
                extra = {'card_min_index': min_idx} if min_idx > 0 else {}
                res = self.catch(card=card, reserve=reserve, throws=max_throws, **extra)
                _remember_min_idx()
        if res == 'box_full':
            return 'box_full'
        if res == 'refused' and spot.kind == 'fight' and self.is_in_fight():
            fight_res = self.field_fight()
            if fight_res == 'shiny':
                return 'shiny'
            if fight_res == 'retreat':
                return 'retreat'
        return res

    def kibo_farm(
        self,
        species_spec,
        count=10,
        method='auto',
        family=True,
        card='cheapest',
        card_reserve=5,
        boss_card='boss',
        boss_reserve=5,
        max_throws=5,
        shiny_action='abort',
        max_wait=MAX_RESPAWN_WAIT,
        now_fn=time.time,
        sleep_fn=None,
        boss_id=0,
    ):
        """
        Continuous targeted species farm loop (e.g. "杀蝶" on `1001004 森彩灵蝶`).

        Resolves all catchable boss/wild/fight spots for the species (or full `petGroup` family),
        enforces the per-boss daily respawn cap (`BOSS_DAILY_LIMIT = 5`, resetting at 04:00 UTC+8),
        orders by boss completion then nearby same-plane wild spots, updates `CardStockRecord`
        after every catch/throw, gracefully falls back from boss spots to wild spots on boss-card
        exhaustion in `auto` mode, and aborts cleanly with zero attacks/releases on `box_full`.

        Returns:
            int: Number of target catches achieved in this call
        """
        logger.hr(f'Kibo farm: {species_spec} ({method}, family={family}, target={count})', level=2)
        self.kibo_card_unreadable = False
        if sleep_fn is None:
            def _wait_screenshots(seconds: float):
                from alasio.base.timer import Timer
                wait_timer = Timer(max(float(seconds), 0.0)).start()
                while not wait_timer.reached():
                    self.device.screenshot()

            sleep_fn = _wait_screenshots

        locked = set(getattr(self, 'teleport_locked', ()))
        if not getattr(self.config, 'is_template_config', False):
            from tasks.map.world.teleports import TeleportRecord
            locked |= {t.id for t in TeleportRecord.for_config(self.config.config_name).teleports()}
        spots_list = resolve_farm_spots(
            species_spec,
            include_family=family,
            method=method,
            locked=locked,
            boss_id=boss_id,
        )
        if not spots_list:
            logger.warning(f'No reachable farm spots found for {species_spec!r} (method={method})')
            return 0
        logger.info(f'Farm spots ({len(spots_list)}): {[s.detail for s in spots_list[:6]]}')

        if self.kibo_log is None and not getattr(self.config, 'is_template_config', False):
            from tasks.kibo.target import KiboSpotLog
            self.kibo_log = KiboSpotLog.for_config(self.config)
        self.kibo_no_card = False
        self.kibo_boss_no_card = False
        self.kibo_box_full = False
        self._farm_card_min_by_plane = {}

        has_wild = any(s.kind != 'boss' for s in spots_list)
        blocked = set()
        now_ts = now_fn()
        boss_daily = self.kibo_boss_daily(now=now_ts)
        for s in spots_list:
            if s.kind == 'boss' and s.boss is not None and boss_daily.is_exhausted(s.boss.id, now=now_ts):
                blocked.add(s.key)
                cnt = boss_daily.count(s.boss.id, now=now_ts)
                logger.info(
                    f'{s.detail} reached daily respawn limit ({cnt}/{BOSS_DAILY_LIMIT}), switching to wild spots'
                )

        def _handle_boss_no_cards():
            self.kibo_boss_no_card = True
            if method == 'auto' and has_wild:
                for s in spots_list:
                    if s.kind == 'boss':
                        blocked.add(s.key)
                logger.warning(
                    f'Boss cards reached reserve {boss_reserve}, blocking boss spots and switching to wild spots'
                )
                return False
            logger.warning(f'No {boss_card} cards left above BossCardReserve {boss_reserve}')
            self.kibo_no_card = True
            return True

        stock = self.kibo_card_stock()
        if any(s.kind == 'boss' and s.key not in blocked for s in spots_list):
            if not boss_card_choice(stock_record=stock, reserve=boss_reserve, card=boss_card)[0]:
                if _handle_boss_no_cards():
                    return 0

        cooldowns = {}
        spot_caught = {}
        boss_reloaded = set()
        caught = 0
        boss_failures = 0
        wild_failures = 0
        last_plane = 0
        last_pos = None

        while caught < count:
            cur_plane = getattr(self.minimap, 'plane', 0) or last_plane
            cur_pos = getattr(self.minimap, 'position', None)
            if cur_pos is None and cur_plane == last_plane:
                cur_pos = last_pos
            spot, wait = select_next_farm_spot(
                spots_list,
                cooldowns,
                now_fn(),
                blocked=blocked,
                current_plane=cur_plane,
                current_pos=cur_pos,
            )
            if spot is None:
                logger.warning('No unblocked farm spots remaining (daily cap / shiny protection / exhausted)')
                break
            if wait > max_wait:
                logger.info(f'Next spot {spot.detail} respawns in {wait:.0f}s (> {max_wait:.0f}s), stopping farm')
                break
            if wait > 0:
                logger.info(f'Waiting {wait:.0f}s for {spot.detail} respawn')
                target_ts = now_fn() + wait
                slept = 0.0
                while slept < wait:
                    rem = min(wait - slept, target_ts - now_fn())
                    if rem <= 0:
                        break
                    step = min(rem, 10.0)
                    self.device.stuck_record_clear()
                    sleep_fn(step)
                    slept += step

            in_place = self.farm_is_at_spot(spot)
            if not self.farm_goto_spot(spot):
                cooldowns[spot.key] = now_fn() + 300.0
                if spot.kind == 'boss':
                    boss_failures += 1
                    if boss_failures >= self.BOSS_FAILURES_IN_ROW:
                        logger.warning('Too many consecutive boss navigation failures, blocking boss spots')
                        for s in spots_list:
                            if s.kind == 'boss':
                                blocked.add(s.key)
                        if not any(s.key not in blocked for s in spots_list):
                            break
                else:
                    wild_failures += 1
                    if wild_failures >= self.FAILURES_IN_ROW:
                        logger.warning('Too many consecutive wild navigation failures, blocking wild spots')
                        for s in spots_list:
                            if s.kind != 'boss':
                                blocked.add(s.key)
                        if not any(s.key not in blocked for s in spots_list):
                            break
                continue
            last_plane = spot.plane
            last_pos = spot.position

            if spot.kind == 'boss':
                outcome = self.boss_weaken_and_catch(
                    spot.boss,
                    card=boss_card,
                    reserve=boss_reserve,
                    max_throws=max_throws,
                    shiny_action=shiny_action,
                )
                if outcome.status == 'caught':
                    caught += 1
                    boss_failures = 0
                    boss_reloaded.discard(spot.key)
                    now_ts = now_fn()
                    cooldowns[spot.key] = now_ts + (spot.reborn_seconds or 60)
                    self.kibo_caught_add(spot.target)
                    logger.attr('KiboFarmProgress', f'{caught}/{count} ({spot.detail})')
                    if spot.boss is not None:
                        daily_cnt = boss_daily.add(spot.boss.id, now=now_ts)
                        boss_daily.save()
                        if daily_cnt >= BOSS_DAILY_LIMIT:
                            blocked.add(spot.key)
                            logger.info(
                                f'{spot.detail} reached daily respawn limit ({daily_cnt}/{BOSS_DAILY_LIMIT}), '
                                f'switching to wild spots'
                            )
                    stock = self.kibo_card_stock()
                    if (
                        caught < count
                        and not boss_card_choice(stock_record=stock, reserve=boss_reserve, card=boss_card)[0]
                    ):
                        if _handle_boss_no_cards():
                            break
                elif outcome.status == 'no_boss_cards':
                    if _handle_boss_no_cards():
                        break
                elif outcome.status == 'card_unreadable':
                    self.kibo_card_unreadable = True
                    break
                elif outcome.status == 'box_full':
                    self.kibo_box_full = True
                    logger.warning('奇波小屋已满，停止星结（不会自动放生）')
                    break
                elif outcome.status == 'shiny':
                    blocked.add(spot.key)
                    continue
                elif outcome.status == 'retreat':
                    logger.warning('Team HP low during boss farm, stopping')
                    break
                elif outcome.status == 'none':
                    now_ts = now_fn()
                    if in_place and spot.key not in boss_reloaded:
                        boss_reloaded.add(spot.key)
                        logger.info(f'{spot.detail} not found after waiting in place, retrying with 1 zone reload')
                        if self.farm_reload_spot(spot):
                            cooldowns[spot.key] = now_ts
                            last_pos = None
                            continue
                        if spot.boss is not None:
                            boss_daily.mark_exhausted(spot.boss.id, now=now_ts)
                            boss_daily.save()
                        blocked.add(spot.key)
                        logger.info(f'{spot.detail} zone reload unavailable, blocking for today')
                        continue
                    if spot.key not in boss_reloaded:
                        boss_reloaded.add(spot.key)
                        cooldowns[spot.key] = now_ts + max(spot.reborn_seconds or 60, BOSS_WAIT_PREFER_SECONDS + 5.0)
                        logger.info(f'{spot.detail} absent on arrival, will re-check once after respawn window')
                        continue
                    if spot.boss is not None:
                        boss_daily.mark_exhausted(spot.boss.id, now=now_ts)
                        boss_daily.save()
                    blocked.add(spot.key)
                    logger.info(f'{spot.detail} still absent after zone reload, blocking for today')
                    continue
                else:
                    now_ts = now_fn()
                    if outcome.status == 'died' and spot.boss is not None:
                        boss_reloaded.discard(spot.key)
                        daily_cnt = boss_daily.add(spot.boss.id, now=now_ts)
                        boss_daily.save()
                        if daily_cnt >= BOSS_DAILY_LIMIT:
                            blocked.add(spot.key)
                            logger.info(
                                f'{spot.detail} reached daily respawn limit ({daily_cnt}/{BOSS_DAILY_LIMIT}), '
                                f'switching to wild spots'
                            )
                            continue
                    if outcome.status != 'died' and hasattr(self, 'field_retreat'):
                        # Boss may still be alive & aggroed; retreat before any cooldown wait so it cannot wipe team
                        self.field_retreat()
                    cd = (spot.reborn_seconds or 60) if outcome.status == 'died' else 15
                    cooldowns[spot.key] = now_ts + cd
                    boss_failures += 1
                    if boss_failures >= self.BOSS_FAILURES_IN_ROW:
                        logger.warning('Too many consecutive boss farm failures, blocking boss spots')
                        for s in spots_list:
                            if s.kind == 'boss':
                                blocked.add(s.key)
                        if not any(s.key not in blocked for s in spots_list):
                            break
            else:
                res = self.farm_wild_spot(spot, card=card, reserve=card_reserve, max_throws=max_throws)
                if res == 'caught':
                    caught += 1
                    wild_failures = 0
                    self.kibo_caught_add(spot.target)
                    logger.attr('KiboFarmProgress', f'{caught}/{count} ({spot.detail})')
                    spot_cap = min(max(int(getattr(spot.target, 'item_id', 1) or 1), 1), 4)
                    done_here = spot_caught.get(spot.key, 0) + 1
                    if spot.kind == 'fight' and done_here < spot_cap and caught < count:
                        # Multi-spawn fixed camp (e.g. 2-4 butterflies): stay in place to harvest the rest
                        spot_caught[spot.key] = done_here
                    else:
                        spot_caught.pop(spot.key, None)
                        cooldowns[spot.key] = now_fn() + (spot.reborn_seconds or WILD_RETRY_SECONDS)
                elif res == 'no_card':
                    self.kibo_no_card = True
                    break
                elif res == 'card_unreadable':
                    self.kibo_card_unreadable = True
                    break
                elif res == 'box_full':
                    self.kibo_box_full = True
                    logger.warning('奇波小屋已满，停止星结（不会自动放生）')
                    break
                elif res == 'shiny':
                    blocked.add(spot.key)
                    continue
                elif res == 'retreat':
                    logger.warning('Team HP low during farm, stopping')
                    break
                else:
                    had_catch = spot_caught.pop(spot.key, 0) > 0
                    cooldowns[spot.key] = now_fn() + (spot.reborn_seconds or WILD_RETRY_SECONDS)
                    if not had_catch:
                        wild_failures += 1
                        if wild_failures >= self.FAILURES_IN_ROW:
                            logger.warning('Too many consecutive wild farm misses, blocking wild spots')
                            for s in spots_list:
                                if s.kind != 'boss':
                                    blocked.add(s.key)
                            if not any(s.key not in blocked for s in spots_list):
                                break

        if self.kibo_follower_was_out:
            self.ui_goto_main()
            self.follower_set(True)
        return caught

    def kibo_hunt_regional_explore(self, planes=(100000, 101000), limit=None) -> int:
        """
        Sweep all missing regional `星结奇波` species counted by the official `探索度` panel
        (`explore.json` `exploreType` 5 & 9), covering `boss`, `fight` (`enemy_fixed` camps),
        and `wild` habitats in clustered `(plane, teleport, distance)` order.
        """
        from tasks.codex.record import CodexRecord
        from tasks.map.route.extra import regional_explore_kibos
        from tasks.map.world.teleports import TeleportRecord

        codex = CodexRecord.for_config(self.config)
        locked = set(getattr(self, 'teleport_locked', ()))
        if not getattr(self.config, 'is_template_config', False):
            locked |= {t.id for t in TeleportRecord.for_config(self.config.config_name).teleports()}

        candidates = []
        seen = set()
        for pid in planes:
            for sid in regional_explore_kibos(plane=pid):
                if sid in seen or codex.has(sid):
                    continue
                seen.add(sid)
                spots_list = resolve_farm_spots(sid, include_family=False, method='auto', locked=locked)
                if not spots_list:
                    continue
                best = spots_list[0]
                tp_id = best.teleport.id if best.teleport is not None else 0
                kind_ord = 0 if best.kind == 'boss' else (1 if best.kind == 'fight' else 2)
                candidates.append((best.plane, kind_ord, tp_id, best.metres, sid))

        candidates.sort()
        logger.info(f'Regional explore kibo hunt: {len(candidates)} missing reachable species across {planes}')
        total_caught = 0
        for _plane, _kord, _tpid, _dist, sid in candidates:
            if limit is not None and limit.reached():
                break
            if codex.has(sid):
                continue
            got = self.kibo_farm(
                sid,
                count=1,
                method='auto',
                family=False,
                card=self.config.KiboCatch.Card,
                card_reserve=self.config.KiboCatch.CardReserve,
                boss_card='boss',
                boss_reserve=self.config.KiboCatch.BossCardReserve,
                shiny_action=self.config.KiboCatch.ShinyBossAction,
                max_wait=0.0,
            )
            if got > 0:
                total_caught += got
                actual = getattr(self, 'caught_kibo', None)
                if actual is not None:
                    codex.add(actual)
                else:
                    codex.add(sid)
                codex.save()
            if self.kibo_no_card or self.kibo_card_unreadable or self.kibo_box_full:
                break
        return total_caught
