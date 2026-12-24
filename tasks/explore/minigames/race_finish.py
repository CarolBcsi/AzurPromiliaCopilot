"""T02 finish: back to the world after the last pickup, the finish chests, and the same chests on a later visit.

PL12081, 2026-12-15 09:12:24: 13/14 at 42.7 s, then the HUD and clock went on the last pickup. An
exploration level-up banner and the achievement toast 「星旅·新芽山谷」 covered the world for a few
seconds while three chests stood 8-9 m away; the run was logged as failed and left them. PL10053,
09:07:59: the last pickup at 42.8 s opened the CHALLENGE CLEARED screen with 结算退出 / 重新挑战 instead. It comes
with three stars as well (10041, 12-24 17:17).
"""
import math
import time
from dataclasses import replace

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.race_result.asset import MG_RACE_CLEARED, MG_RACE_RESULT_EXIT
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.chest.indicator import chest_indicators
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, Waypoint
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED

# The finish chests, one of each star. They stand 1.6 to 2.6 m apart
TIERS = ('chest_2', 'chest_1', 'chest_0')
# From one of them the others are nearer than this, metres
CHESTS_NEAR = 8
# Tries before what is left waits for another visit
CHEST_TRIES = 7


def wait_finish(ui, spec):
    """
    Wait for the world after the last pickup. Overlays without a button (level-up banner, achievement
    toast) are waited out; the CLEARED screen is left by its exit button once seen on two frames.

    Returns:
        bool: If back on the world HUD without the race HUD
    """
    from tasks.explore.minigames.race import _active

    cleared = 0
    world = Timer(1., count=1)
    clicked = Timer(3.)
    for _ in ui.loop(skip_first=False, timeout=Timer(20., count=10)):
        if ui.appear(POPUP_CONFIRM):
            return False
        if ui.is_in_main():
            cleared = 0
            if _active(ui):
                world.clear()
                continue
            if world.start().reached():
                return True
            continue
        world.clear()
        if ui.appear(MG_RACE_CLEARED) and ui.appear(MG_RACE_RESULT_EXIT):
            cleared += 1
            if cleared >= 2 and (not clicked.started() or clicked.reached()):
                logger.info(f'T02 pl={spec.id}: challenge cleared, leaving the result')
                ui.device.click(MG_RACE_RESULT_EXIT)
                clicked.reset()
            continue
        cleared = 0
    logger.warning(f'T02 pl={spec.id}: no world after the finish')
    return False


def _entry(ui, spec, create=False):
    record = getattr(ui, '_active_route_record', None)
    if not isinstance(record, RouteRecord):
        return None, None
    key = spec.to_route_target().key
    if create:
        return record, record.entries.setdefault(key, {'status': 'skipped', 'time': int(time.time()), 'until': 0})
    return record, record.entries.get(key)


def remember_finish(ui, spec, gold):
    """Every seed counted: the finish chests stand until opened, a later visit can claim them without a race."""
    mark_finish(ui, spec, 'gold' if gold else 'cleared')


def forget_finish(ui, spec):
    record, entry = _entry(ui, spec)
    if entry is None or 'race' not in entry.get('rewards', {}):
        return
    del entry['rewards']['race']
    record.save()


def pending_finish(ui, spec):
    """
    Returns:
        str | None: 'gold' or 'cleared' while a finished race still has its chests to claim
    """
    _, entry = _entry(ui, spec)
    if entry is None or entry.get('status') == DONE:
        return None
    state = entry.get('rewards', {}).get('race')
    return state if state in ('gold', 'cleared') else None


def finish_stop(record, target):
    """
    The stop of a finished race is at its chests, not at the sign: 669 m apart on 10107, 299 m on 20042.

    Returns:
        RouteTarget: With the key of the sign, `target` itself without anything to claim
    """
    if target.spawner != 2 or not record.entries.get(target.key, {}).get('rewards', {}).get('race'):
        return target
    spec = minigame_spec(target.ref)
    chests = spec.objects_by_tag('chest_2')
    if len(chests) != 1:
        return target
    x, z, y = spec.object_world_pos(chests[0])
    return replace(target, position=(x, z), height=y)


def land_at_finish(ui, spec, height):
    """
    Fly on to the finish chests and get off there. 20042, 10107 and 10117 on 12-24: let go in the air at the last seed
    she fell past the platform the chests stand on, 12 to 23 m further on, down to 200 m under them.

    Args:
        height: Of the last seed, metres: hers now
    """
    chests = spec.objects_by_tag('chest_2')
    if len(chests) != 1 or not ui.is_flying():
        return
    x, z, y = spec.object_world_pos(chests[0])
    ui.nav_height_set(height, ui.minimap.position)
    result = ui._goto_fly(Waypoint((x, z), threshold=2., height=y, precise=True), climb_s=0, end=True)
    logger.info(f'T02 pl={spec.id}: flight to the finish chests at {(x, z, y)}: {result}')


def _closed_chests(ui):
    """
    The HUD shows every closed chest nearby: 1 to 3 at each finish of 12-24 until they were opened, none after

    Returns:
        list[ChestIndicator] | None: Those at the finish, None without a steady look at the world
    """
    seen, steady = None, Timer(.8, count=2)
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=8)):
        if not ui.is_in_main():
            seen = None
            continue
        chests = [c for c in chest_indicators(ui) if c.distance <= CHESTS_NEAR]
        if seen is None or len(chests) != seen:
            seen = len(chests)
            steady.reset()
        elif chests or steady.reached():
            return chests
    return None


def _walk_to_chest(ui, spec, places, i, walk):
    """Straight to it, she looks at it then. After that from the side away from the others, and from the other side"""
    x, z, y = places[i]
    target, near = places[i], 1.2
    if walk:
        others = places[:i] + places[i + 1:]
        ring = [(x + 1.4 * math.cos(math.radians(a)), z + 1.4 * math.sin(math.radians(a)), y)
                for a in range(0, 360, 15)]
        away = max(range(24), key=lambda k: min(math.dist(ring[k][:2], o[:2]) for o in others))
        target, near = ring[(away + 12 * (walk - 1)) % 24], .4
    ui._mg_move_to(spec.plane, target, threshold=near, allow_fly=False, speed='walk', timeout=8.)
    if ui.is_in_main() and ui.interact_row(CHEST_INTERACTIONS) is None:
        ui._mg_face_nearby(places[i])


def open_finish_chests(ui, spec):
    """
    Open every chest that stands at the finish, wherever the character is among them.

    Returns:
        tuple[int, bool]: How many were opened, and if none is left
    """
    places = [spec.object_world_pos(o) for o in spec.objects_by_tag(*TIERS)]
    closed, opened, walks = _closed_chests(ui), 0, [0] * len(places)
    stays = False
    for _ in range(CHEST_TRIES):
        if not closed or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            break
        if stays or ui.interact_row(CHEST_INTERACTIONS) is None:
            fix = ui.minimap.update(ui.device.image, rotation=False)
            if fix.position is None or fix.camera is None:
                break
            chest = min(closed, key=lambda c: c.distance)
            angle = math.radians(fix.camera + GotoController.CONE_OFFSET + chest.bearing)
            shown = (fix.position[0] + chest.distance * math.sin(angle),
                     fix.position[1] + chest.distance * math.cos(angle))
            i = min(range(len(places)), key=lambda k: math.dist(shown, places[k][:2]) + 2. * walks[k])
            _walk_to_chest(ui, spec, places, i, walks[i])
            walks[i] += 1
        stays = not ui.interact_until_gone(CHEST_INTERACTIONS, wait=2., taps=4, retap=1.2, settle=.6)
        if not stays:
            left = _closed_chests(ui)
            opened += 1 if left is None else max(0, len(closed) - len(left))
            closed = left
    return opened, closed == []


def claim_finish(ui, spec, gold):
    """
    Open the finish chests. Three stars with the gold time, or with a chest of each star.

    Returns:
        str: DONE, or FAILED below three stars, without a chest opened or with one left for another visit
    """
    chests = spec.objects_by_tag('chest_2')
    if len(chests) != 1:
        forget_finish(ui, spec)
        return FAILED
    ui._mg_dismount()
    if not ui._mg_move_to(spec.plane, spec.object_world_pos(chests[0]), threshold=4., allow_fly=not spec.forbid_fly,
                          timeout=60.):
        return FAILED
    ui._mg_dismount()
    opened, empty = open_finish_chests(ui, spec)
    ui.chest_count += opened
    logger.info(f'T02 pl={spec.id}: {opened} finish chests opened, {"none" if empty else "some"} left')
    if not empty:
        return FAILED
    # Opened chests do not come back. A lower tier can still be raced again for gold.
    forget_finish(ui, spec)
    return DONE if opened and (gold or opened == len(TIERS)) else FAILED


def mark_finish(ui, spec, state):
    record, entry = _entry(ui, spec, create=True)
    if entry is None or entry.get('status') == DONE:
        return
    entry.setdefault('rewards', {})['race'] = state
    record.save()
