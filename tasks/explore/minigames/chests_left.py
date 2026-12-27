"""
The chests of a won challenge that still stand: a fact of its own, beside done and the stars (RouteRecord.chests_left).

A challenge with stars gives one chest a star, each once. They come some seconds after the round and stay until
somebody opens them, also over a reload, and the HUD shows a closed one from about 20 m. 12-26 two rounds of 奇波变身
were won and all their chests stayed closed: at 10105 they stood on a ledge over her, at 11027 below the awning the
round had ended on. The record had 11027 as done with two stars from the day before, so nobody would have come back for
the third chest.
"""
import math

from alasio.base.timer import Timer
from alasio.logger import logger

from tasks.chest.indicator import chest_indicators
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import SKIP

# Metres to the furthest of the three places from which the HUD shows a closed chest at each
SEEN = 18.
# Metres an indicator may tell more than the map: it counts the height too
HIGHER = 8
# A race has a finish far from its sign and keeps its own claim (race_finish.py)
RACE = 2


def places(spec):
    """
    Returns:
        dict[str, tuple]: 'chest_0' to 'chest_2' -> (x, z, y), {} for a challenge without these three
    """
    found = {tag: spec.objects_by_tag(tag) for tag in ('chest_2', 'chest_1', 'chest_0')}
    if not spec.is_three_star or any(len(objects) != 1 for objects in found.values()):
        return {}
    return {tag: spec.object_world_pos(objects[0]) for tag, objects in found.items()}


def closed(ui, spec, seconds=2.5):
    """
    Returns:
        int | None: Closed chests the HUD shows about where those of the challenge stand, None if too far away to tell
    """
    here, spots = ui.minimap.position, places(spec)
    if here is None or not spots or getattr(ui.device.image, 'shape', None) != (720, 1280, 3):
        return None
    gaps = [math.dist(here, p[:2]) for p in spots.values()]
    if max(gaps) > SEEN:
        return None
    count, same = None, 0
    for _ in ui.loop(skip_first=False, timeout=Timer(seconds, count=3)):
        if not ui.is_in_main() or ui.is_field_combat():
            count, same = None, 0
            continue
        # An unreadable distance is 0. Better a visit too many than a chest nobody comes for
        now = sum(not i.distance or min(gaps) - 3 <= i.distance <= max(gaps) + HIGHER for i in chest_indicators(ui))
        same = same + 1 if now == count else 1
        count = now
        # One that is there is no accident, that none is takes the whole time
        if count and same >= 2:
            return count
    return count if same >= 2 else None


def note(ui, spec):
    """
    Writes down what still stands of the chests, where that can be told

    Returns:
        int | None: See closed()
    """
    ui._mg_chests = left = closed(ui, spec)
    if left is not None:
        remember_left(ui, spec, left)
    return left


def remember_left(ui, spec, count, stars=None):
    """See RouteRecord.chests_left()"""
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord):
        return
    if count:
        logger.info(f'T{spec.type:02d} pl={spec.id}: {count} reward chests still stand')
        record.chests_left(spec.to_route_target(), count, stars)
    elif spec.to_route_target().key in record.entries:
        record.chests_left(spec.to_route_target(), 0)


def due(ui, spec):
    """If this visit is only for the chests of an earlier round"""
    return is_due(getattr(ui, '_active_route_record', None), spec)


def is_due(record, spec):
    """due() from the record alone, where no route runs"""
    from tasks.explore.minigames.rewards import is_gold_pending

    # Three stars that are not in the record as done yet have their own visit, which ends with that
    return (isinstance(record, RouteRecord) and record.chests_due(spec.to_route_target()) and bool(places(spec))
            and not is_gold_pending(record, spec))


def without_resting(targets, stats, record, now):
    """
    The challenges worth the way: not those of a kind that rests until the next server day (stats.py), or the walk ends
    at a sign where nothing is done (12-25 to 12-27: 32 walks of Chest). Chests that were won before are still fetched.

    Args:
        targets (list[RouteTarget]): minigame_targets()
        stats (MinigameStats):
        record (RouteRecord):
        now (float): time.time()
    """
    return [t for t in targets if not stats.resting(t.spawner, now) or is_due(record, minigame_spec(t.ref))]


def no_round(record, target, now):
    """If a visit is only for something of an earlier round: its chests, a claim, or a look at the tent"""
    return (is_due(record, minigame_spec(target.ref)) or record.to_claim(target) or record.look_due(target, now)
            or record.finish_look_due(target, now))


def fetch(ui, spec):
    """
    A visit without a new round

    Returns:
        str: SKIP, the challenge stays what it was in the record
    """
    record, target = ui._active_route_record, spec.to_route_target()
    record.fetching(target)
    known = record.entries[target.key]['chests'].get('open')
    logger.info(f'小游戏 {spec.id}：之前赢下的宝箱' + ('还没领完，只去领宝箱' if known else '看一眼有没有剩下的') +
                f' / T{spec.type:02d} pl={spec.id}: only for the chests of an earlier round')
    ui._mg_dismount()
    before, left = ui.chest_count, note(ui, spec)
    if left != 0:
        ui._mg_chests = None
        ui._mg_claim_all_rewards(spec, require_chest=True)
        left = note(ui, spec) if ui._mg_chests is None else ui._mg_chests
    opened = ui.chest_count - before
    if opened:
        # So it was won
        record.entries[target.key]['chests'].pop('before', None)
    if left == 0 and opened >= 3 and record.entries[target.key].get('stars', 0) < 3:
        # One chest for every star, and none was missing: a round that was taken for lost, or one played by hand
        logger.info(f'小游戏 {spec.id}：三个宝箱都领到了，记为三星 / '
                    f'T{spec.type:02d} pl={spec.id}: all three chests were there, so it was won with three stars')
        record.done(target, stars=3)
    if left != 0:
        # Still there, or she did not get near enough to tell
        record.chests_missed(target)
    elif known and not opened and record.entries[target.key].get('stars') == 3:
        from tasks.explore.minigames.marker import log_marker_tick

        if log_marker_tick(ui, spec, 'at the chests of a won round') is False:
            # The tick is for all three. The round was none, then (20202 12-21)
            record.chests_unearned(target)
    logger.info(f'T{spec.type:02d} pl={spec.id}: {opened} chests opened, '
                f'{"unknown how many" if left is None else left} still there')
    return SKIP


def choose_looks(record, targets):
    """
    Records of older versions do not tell if the chests of a won challenge were opened: a look at each of them, once,
    some a day (RouteRecord.look_at_chests).
    """
    if not isinstance(record, RouteRecord):
        return
    wanted = [t for t in targets if t.spawner != RACE and places(minigame_spec(t.ref))]
    chosen = record.look_at_chests(wanted)
    if chosen:
        logger.info(f'Challenges won earlier, a look for chests left there: {[t.ref for t in chosen]}')
