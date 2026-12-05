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
import math
import time

from alasio.logger import logger
from module.config.config_file import ConfigFile

from tasks.combat.boss_catch import boss_card_choice, is_boss_catchable
from tasks.kibo.hunt import HUNT_PLANES, fogged_regions, route_metres, spots, usable_landings
from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.target import SPOT_LINK, group_spots, spot_target
from tasks.map.keywords import MapRegion, Teleport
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
# Distance within which we are already standing at a spot (skip teleport/long walk)
AT_SPOT_METRES = 18.0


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

            # Fixed / enemy camps from KiboSource.fights (e.g. enemy_fixed 10-minute respawn)
            if src.fights:
                f_by_plane = {}
                for f in src.fights:
                    plane, x, z = f[0], f[1], f[2]
                    if plane in landings and _region_id(plane, x, z) not in fog:
                        f_by_plane.setdefault(plane, []).append((x, z))
                for plane, pts in f_by_plane.items():
                    for mid, cnt in spots(pts, link=SPOT_LINK):
                        pos = (round(mid[0], 1), round(mid[1], 1))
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

    found.sort(key=lambda s: (0 if s.kind == 'boss' else (1 if s.kind == 'wild' else 2), s.metres, s.key))
    return found


def select_next_farm_spot(spots_list, cooldowns, now, blocked=()):
    """
    Pick the next best `FarmSpot` ordered by shortest ready wait + travel time.
    Any ready spot (`wait == 0`) precedes spots on respawn cooldown.

    Returns:
        tuple[FarmSpot | None, float]: `(spot, wait_seconds)`
    """
    active = [s for s in spots_list if s.key not in blocked]
    if not active:
        return None, 0.0

    def rank(spot):
        wait = max(0.0, cooldowns.get(spot.key, 0.0) - now)
        kind_bias = 0 if spot.kind == 'boss' else (1 if spot.kind == 'wild' else 2)
        if wait <= 0:
            return (0, kind_bias, spot.metres, spot.key)
        return (1, wait + spot.travel_seconds, kind_bias, spot.metres, spot.key)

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

    def _farm_engaged_target_boss(self):
        spot = self._farm_target_spot
        if spot is None or spot.kind != 'boss':
            return False
        from tasks.combat.boss_catch import boss_hp_ratio
        if boss_hp_ratio(self.device.image) is not None:
            return True
        here = getattr(self.minimap, 'position', None)
        plane = getattr(self.minimap, 'plane', 0)
        return plane == spot.plane and here is not None and math.dist(here, spot.position) <= 45.0

    def handle_world_combat(self):
        if self._farm_engaged_target_boss():
            logger.info(f'Target boss {self._farm_target_spot.detail} aggroed during approach, handing off to catch')
            self._farm_boss_engaged = True
            return False
        return super().handle_world_combat()

    def handle_walk_combat(self):
        if self._farm_engaged_target_boss():
            logger.info(f'Target boss {self._farm_target_spot.detail} aggroed during walk, handing off to catch')
            self._farm_boss_engaged = True
            return False
        return super().handle_walk_combat()

    def farm_goto_spot(self, spot):
        """
        Navigate to `spot` unless already standing within `AT_SPOT_METRES` on the same map.

        Returns:
            bool: True if arrived at `spot` (or engaged target boss during approach)
        """
        here = getattr(self.minimap, 'position', None)
        plane = getattr(self.minimap, 'plane', 0)
        if plane == spot.plane and here is not None and math.dist(here, spot.position) <= AT_SPOT_METRES:
            return True
        threshold = 10.0 if spot.kind == 'boss' else self.STOP_THRESHOLD
        height = (getattr(spot.boss, 'height', None) or None) if spot.boss is not None else None
        self._farm_target_spot = spot if spot.kind == 'boss' else None
        self._farm_boss_engaged = False
        try:
            arrived = bool(self.world_goto(spot.plane, spot.position, threshold=threshold, height=height))
            return arrived or self._farm_boss_engaged
        finally:
            self._farm_target_spot = None
            self._farm_boss_engaged = False

    def farm_wild_spot(self, spot, card='cheapest', reserve=5, max_throws=5):
        """
        Catch a wild/camp kibo at `spot`: look for name plate, approach, throw card.
        If `spot.kind == 'fight'` and enemies aggro (`refused`), fight/clear via `field_fight`.

        Returns:
            str: `'caught'`, `'no_card'`, `'none'`, `'missed'`, `'refused'`, `'shiny'`, `'retreat'`
        """
        self.kibo_follower_away()
        bearing = self.kibo_look()
        if bearing is None:
            return 'none'
        plate_y = self.kibo_sighted['plate_y'] if self.kibo_sighted else 0
        from tasks.kibo.kibo import KIBO_FAR_Y
        steps = self.kibo_approach(bearing, far=plate_y < KIBO_FAR_Y)
        if self.kibo_sighted is not None:
            self.kibo_sighted['runs'] = steps
        res = self.catch(card=card, reserve=reserve, throws=max_throws)
        if res == 'refused' and spot.kind == 'fight':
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
        orders by shortest travel/respawn wait, waits out remaining `reborn` cooldowns up to
        `max_wait`, updates `CardStockRecord` after every catch/throw, and stops cleanly when
        `count` catches are reached or cards dip to `reserve` (signaling `self.kibo_no_card = True`).

        Returns:
            int: Number of target catches achieved in this call
        """
        logger.hr(f'Kibo farm: {species_spec} ({method}, family={family}, target={count})', level=2)
        if sleep_fn is None:
            sleep_fn = time.sleep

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

        stock = self.kibo_card_stock()
        if all(s.kind == 'boss' for s in spots_list):
            if stock.known and boss_card_choice(stock_record=stock, reserve=boss_reserve, card=boss_card)[1] is None:
                logger.warning(f'No {boss_card} cards left above BossCardReserve {boss_reserve}')
                self.kibo_no_card = True
                return 0

        if self.kibo_log is None and not getattr(self.config, 'is_template_config', False):
            from tasks.kibo.target import KiboSpotLog
            self.kibo_log = KiboSpotLog.for_config(self.config)
        self.kibo_no_card = False

        cooldowns = {}
        blocked = set()
        caught = 0
        failures = 0

        while caught < count:
            spot, wait = select_next_farm_spot(spots_list, cooldowns, now_fn(), blocked=blocked)
            if spot is None:
                logger.warning('No unblocked farm spots remaining (shiny protection or exhausted)')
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

            if not self.farm_goto_spot(spot):
                cooldowns[spot.key] = now_fn() + 300.0
                failures += 1
                if failures >= self.FAILURES_IN_ROW:
                    logger.warning('Too many farm navigation failures in a row, stopping')
                    break
                continue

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
                    failures = 0
                    cooldowns[spot.key] = now_fn() + (spot.reborn_seconds or 60)
                    self.kibo_caught_add(spot.target)
                    logger.attr('KiboFarmProgress', f'{caught}/{count} ({spot.detail})')
                    stock = self.kibo_card_stock()
                    if (
                        caught < count
                        and stock.known
                        and boss_card_choice(stock_record=stock, reserve=boss_reserve, card=boss_card)[1] is None
                    ):
                        logger.warning(f'Boss cards reached reserve {boss_reserve}, stopping farm')
                        self.kibo_no_card = True
                        break
                elif outcome.status == 'no_boss_cards':
                    self.kibo_no_card = True
                    break
                elif outcome.status == 'shiny':
                    blocked.add(spot.key)
                    continue
                elif outcome.status == 'retreat':
                    logger.warning('Team HP low during boss farm, stopping')
                    break
                else:
                    if outcome.status != 'died' and hasattr(self, 'field_retreat'):
                        # Boss may still be alive & aggroed; retreat before any cooldown wait so it cannot wipe team
                        self.field_retreat()
                    cd = (spot.reborn_seconds or 60) if outcome.status == 'died' else 15
                    cooldowns[spot.key] = now_fn() + cd
                    failures += 1
                    if failures >= self.BOSS_FAILURES_IN_ROW:
                        logger.warning('Too many consecutive boss farm failures, stopping')
                        break
            else:
                res = self.farm_wild_spot(spot, card=card, reserve=card_reserve, max_throws=max_throws)
                if res == 'caught':
                    caught += 1
                    failures = 0
                    cooldowns[spot.key] = now_fn() + (spot.reborn_seconds or WILD_RETRY_SECONDS)
                    self.kibo_caught_add(spot.target)
                    logger.attr('KiboFarmProgress', f'{caught}/{count} ({spot.detail})')
                elif res == 'no_card':
                    self.kibo_no_card = True
                    break
                elif res == 'shiny':
                    blocked.add(spot.key)
                    continue
                elif res == 'retreat':
                    logger.warning('Team HP low during farm, stopping')
                    break
                else:
                    cooldowns[spot.key] = now_fn() + (spot.reborn_seconds or WILD_RETRY_SECONDS)
                    failures += 1
                    if failures >= self.FAILURES_IN_ROW:
                        logger.warning('Too many consecutive farm misses, stopping')
                        break

        if self.kibo_follower_was_out:
            self.ui_goto_main()
            self.follower_set(True)
        return caught
