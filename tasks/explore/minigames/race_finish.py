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
from tasks.map.route.record import RouteRecord, server_day
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED

# The finish chests, one of each star. They stand 1.6 to 2.6 m apart
TIERS = ('chest_2', 'chest_1', 'chest_0')
# An indicator is at most this far off its chest, metres: up to 1.7 on the finishes of 12-24, 2.3 for one just behind
# her. Another challenge has some 4.3 m from those of 20039
CHEST_OFF = 2.5
# So close to one its indicator shows 0 m, as an unreadable one does
UNDERFOOT = 1.2
# Metres beside the chests and least metres under them for her to be below their platform, how much the metres of the
# indicator may differ from the mesh, and degrees from the top of the view its place on the rim may be
UNDER_ASIDE, UNDER_LEAST, UNDER_OFF, OVER_HEAD = 8., 5., 4., 25.
# Metres round the chests in which she can stand and see none, and those a floor may be off their height
FLOOR_R, HEIGHT_OFF = 5., 3.
# Days on which a claim is looked at without a chest in sight before it is dropped
LOOK_DAYS = 3
# Seconds the indicator of an opened chest may still stand there
FADES = 4.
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
                ui._mg_proven = True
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


def remember_finish(ui, spec, state):
    """
    Every seed counted: the finish chests stand until opened, a later visit can claim them without a race.

    Args:
        state: One of RACE_FINISHES. Where the clock is too close to tell, the chests do
    """
    _, entry = _entry(ui, spec, create=True)
    if entry is None or entry.get('status') == DONE:
        return
    entry.setdefault('rewards', {})['race'] = state
    entry['rewards'].pop('race_days', None)
    ui._active_route_record.save()


def forget_finish(ui, spec):
    record, entry = _entry(ui, spec)
    if entry is None or 'race' not in entry.get('rewards', {}):
        return
    del entry['rewards']['race']
    entry['rewards'].pop('race_days', None)
    entry.setdefault('finish', {'day': 0})['look'] = 'done'
    record.save()


def pending_finish(ui, spec):
    """
    Returns:
        str | None: What remember_finish() kept, while a finished race still has its chests to claim
    """
    record, entry = _entry(ui, spec)
    if entry is None or entry.get('status') == DONE:
        return None
    return record.race_finish(spec.to_route_target())


def finish_stop(record, target):
    """
    The stop of a finished race is at its chests, not at the sign: 669 m apart on 10107, 299 m on 20042.

    Returns:
        RouteTarget: With the key of the sign, `target` itself without anything to claim or to look for
    """
    if target.spawner != 2 or not (record.race_finish(target) or record.finish_look_due(target)):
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


def closed_chests(ui, places):
    """
    The HUD shows every closed chest nearby: 1 to 3 at each finish of 12-24 until they were opened, none after

    Args:
        places: Where the finish chests stand

    Returns:
        list[tuple] | None: World (x, z) of those at the finish, nearest first. None without a steady look at the world
    """
    seen, steady = None, Timer(.8, count=2)
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=8)):
        fix = ui.minimap.update(ui.device.image, rotation=False) if ui.is_in_main() else None
        if not fix or fix.position is None or fix.camera is None:
            seen = None
            continue
        here = tuple(fix.position[:2])
        chests = chest_indicators(ui)
        if any(not c.distance and (c.held or min(math.dist(here, o[:2]) for o in places) > UNDERFOOT) for c in chests):
            # Not readable, that one can be anywhere
            seen = None
            continue
        points = []
        for chest in chests:
            angle = math.radians(fix.camera + GotoController.CONE_OFFSET + chest.bearing)
            points.append((here[0] + chest.distance * math.sin(angle), here[1] + chest.distance * math.cos(angle)))
        points = [p for p in points if min(math.dist(p, o[:2]) for o in places) <= CHEST_OFF]
        if seen is None or len(points) != seen:
            seen = len(points)
            steady.reset()
        elif points or steady.reached():
            return points
    return None


def _closed_after(ui, places, before):
    """
    20039, 12-25 06:05: the indicator of the chest she had just opened stood there for 3 s more, until its things had
    fallen. It was taken for another one, 40 s of walking round it followed and the chest did not count.

    Args:
        before: How many were closed before one was opened

    Returns:
        list[tuple] | None: See closed_chests()
    """
    fades = Timer(FADES, count=3).start()
    left = closed_chests(ui, places)
    while left is not None and len(left) >= before and not fades.reached():
        left = closed_chests(ui, places)
    return left


def _floor_under(ui, spec, places):
    """
    20042, 12-25 05:36: the flight to the finish came down at the foot of the tower its platform stands on. The chests
    were 24 m over her head, no indicator was at the finish and they were given up as opened. An indicator tells the
    metres in space, the mesh the floors under the platform.

    Args:
        places: Where the finish chests stand

    Returns:
        tuple | None: (x, z, height) of the floor she stands on if that is one below the chests
    """
    mesh = getattr(load_walk(spec.plane), 'mesh', None)
    if mesh is None:
        return None
    seen = Timer(.6, count=2)
    last = None
    for _ in ui.loop(skip_first=False, timeout=Timer(4., count=6)):
        fix = ui.minimap.update(ui.device.image, rotation=False) if ui.is_in_main() else None
        if not fix or fix.position is None:
            seen.clear()
            continue
        here, floor = tuple(fix.position[:2]), None
        # What is ahead on her floor is in the view, one held at the top of it is over her
        over = [c for c in chest_indicators(ui) if c.held and abs(c.bearing) <= OVER_HEAD]
        for chest in over:
            for x, z, y in places:
                aside = math.dist(here, (x, z))
                if aside > UNDER_ASIDE or chest.distance <= max(aside, UNDER_LEAST):
                    continue
                up = math.sqrt(chest.distance ** 2 - aside ** 2)
                floors = [float(mesh.height(t, here)) for t in mesh.candidates(here, radius=UNDER_ASIDE)]
                floor = min((h for h in floors if h < y - UNDER_LEAST and abs(y - h - up) <= UNDER_OFF),
                            key=lambda h: abs(y - h - up), default=floor)
        # Her place moves by some 10 cm between two looks, so on a slope does the height of the floor: 20042, 06:41:32
        if (floor is None) != (last is None) or floor is not None and abs(floor - last) > UNDER_OFF:
            last = floor
            seen.reset()
        elif seen.start().reached():
            return None if floor is None else (*here, floor)
    return None


def _open_sky(spec, here, floor):
    """
    Returns:
        tuple | None: The nearest place on her floor, (x, z), over which nothing is on the mesh
    """
    walk = load_walk(spec.plane)
    ways = []
    for metres in (10., 15., 20., 26.):
        for a in range(0, 360, 30):
            to = here[0] + metres * math.sin(math.radians(a)), here[1] + metres * math.cos(math.radians(a))
            heights = [float(walk.mesh.height(t, to)) for t in walk.mesh.candidates(to, radius=6.)]
            level = [h for h in heights if abs(h - floor) <= 6.]
            if not level or max(heights) > max(level) + 1.:
                continue
            plan = walk.plan(here, to, radius=1., heights=(floor, level[0]))
            if plan.ok:
                ways.append((sum(math.dist(p[:2], q[:2]) for p, q in zip([here, *plan.points], plan.points)), to))
        if ways:
            return min(ways)[1]
    return None


def _up_to_chests(ui, spec, places, below):
    """
    From a floor below the platform of the chests: out from under it, then a flight that climbs all of it first.

    Args:
        below: _floor_under()

    Returns:
        bool: If she is at the chests
    """
    x, z, y = places[0]
    here, floor = below[:2], below[2]
    logger.info(f'T02 pl={spec.id}: {y - floor:.0f} m below the finish chests, up to them')
    ui.nav_height_set(floor, here)
    aside = _open_sky(spec, here, floor)
    if aside is not None:
        ui._mg_move_to(spec.plane, (*aside, floor), threshold=2., allow_fly=False, timeout=30.)
    result = ui._goto_fly(Waypoint((x, z), threshold=2., height=y, precise=True), end=True)
    logger.info(f'T02 pl={spec.id}: flight up to the finish chests: {result}')
    ui._mg_dismount()
    if result != ['arrive'] or _floor_under(ui, spec, places) is not None:
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return fix.position is not None and math.dist(fix.position[:2], (x, z)) <= UNDER_ASIDE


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
    closed, opened, walks = closed_chests(ui, places), 0, [0] * len(places)
    stays = False
    for _ in range(CHEST_TRIES):
        if not closed or ui.is_field_combat() or ui.appear(POPUP_CONFIRM):
            break
        if stays or ui.interact_row(CHEST_INTERACTIONS) is None:
            i = min(range(len(places)), key=lambda k: math.dist(closed[0], places[k][:2]) + 2. * walks[k])
            _walk_to_chest(ui, spec, places, i, walks[i])
            walks[i] += 1
        stays = not ui.interact_until_gone(CHEST_INTERACTIONS, wait=2., taps=4, retap=1.2, settle=.6)
        left = closed_chests(ui, places) if stays else _closed_after(ui, places, len(closed))
        if left is not None or not stays:
            opened += 1 if left is None else max(0, len(closed) - len(left))
            closed = left
    return opened, closed == []


def _one_floor(spec, place):
    """
    20042, 12-25 05:36: the flight to the finish came down at the foot of the tower its platform stands on. The chests
    were 24 m over her head, none was seen at the finish, and the claim was taken out of the record.

    Args:
        place: Of the chests, (x, z, height)

    Returns:
        bool: If she can only stand at their height there, the mesh has no other floor under or over them
    """
    mesh = getattr(load_walk(spec.plane), 'mesh', None)
    if mesh is None:
        return False
    floors = [float(mesh.height(t, place[:2])) for t in mesh.candidates(place[:2], radius=FLOOR_R)]
    return bool(floors) and all(abs(floor - place[2]) <= HEIGHT_OFF for floor in floors)


def _keep_claim(ui, spec):
    """
    No chest in sight, and she may stand on another floor than theirs: the claim stays for LOOK_DAYS days. After that
    they are taken to be opened by hand, a claim keeps the race from being ridden again.

    Returns:
        bool: If it stays
    """
    record, entry = _entry(ui, spec)
    if entry is None or 'race' not in entry.get('rewards', {}):
        return False
    days = sorted({*entry['rewards'].get('race_days', []), server_day(time.time())})
    entry['rewards']['race_days'] = days
    record.save()
    logger.info(f'T02 pl={spec.id}: no finish chest in sight, but there is more than one floor here. '
                f'Day {len(days)} of {LOOK_DAYS}')
    return len(days) < LOOK_DAYS


def claim_finish(ui, spec, state, new=True):
    """
    Open the finish chests, one for each star that was not won before. The claim stays in the record until the chests
    were opened, or none stands there with her at their height.

    Args:
        state: See remember_finish()
        new: If a star may be new, its chest has to stand there. Not after a race that was no better than earlier ones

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
    places = [spec.object_world_pos(o) for o in spec.objects_by_tag(*TIERS)]
    below = _floor_under(ui, spec, places)
    if below is not None and not _up_to_chests(ui, spec, places, below):
        logger.warning(f'T02 pl={spec.id}: the finish chests are still above her, left for another visit')
        return FAILED
    opened, empty = open_finish_chests(ui, spec)
    ui.chest_count += opened
    logger.info(f'T02 pl={spec.id}: {opened} finish chests opened, {"none" if empty else "some"} left')
    if not empty:
        return FAILED
    if new and not opened and not _one_floor(spec, spec.object_world_pos(chests[0])) and _keep_claim(ui, spec):
        return FAILED
    # Opened chests do not come back. A lower tier can still be raced again for gold.
    forget_finish(ui, spec)
    if not opened:
        return FAILED
    # Chests of earlier stars can stand there too: three stars only where the clock allows them
    by_chests = min(2 if state == 'cleared' else 3, (ui._mg_stars_before or 0) + opened)
    ui._mg_stars = 3 if state == 'gold' else max(ui._mg_stars or 0, by_chests)
    return DONE if ui._mg_stars == 3 else FAILED


def choose_finish_look(record, targets):
    """
    Until 0.4.27 the claim of finish chests on a platform over her was dropped, and the record does not tell which: one
    won race a day gets one look at its finish, the one with the nearest way from another stop of this run.

    Args:
        targets: All challenges of the plane that may be played
    """
    places = {}
    for target in targets:
        if target.spawner != 2 or not record.entries.get(target.key, {}).get('stars'):
            continue
        spec = minigame_spec(target.ref)
        chests = spec.objects_by_tag('chest_2')
        if len(chests) == 1 and not _one_floor(spec, spec.object_world_pos(chests[0])):
            places[target] = spec.object_world_pos(chests[0])[:2]
    others = [t.position for t in record.filter(targets)] if places else []
    chosen = record.look_at_finish(sorted(places, key=lambda t: min(
        (math.dist(places[t], o) for o in others), default=math.inf)))
    if chosen is not None:
        logger.info(f'T02 pl={chosen.ref}: won earlier, its finish is on a platform: one look for chests left there')


def look_due(ui, spec):
    record, entry = _entry(ui, spec)
    return entry is not None and record.finish_look_due(spec.to_route_target())


def look_at_finish(ui, spec):
    """
    The look of choose_finish_look(). Chests that are left get a claim, like those of a race just won.

    Returns:
        str: DONE with three stars, else FAILED: it can be raced again. FAILED with chests left as well
    """
    record, entry = _entry(ui, spec)
    target, stars = spec.to_route_target(), entry['stars']
    logger.info(f'T02 pl={spec.id}: won with {stars} stars earlier, looking for chests left at the finish')
    record.finish_looked(target)
    entry.update(status=FAILED, until=0)
    remember_finish(ui, spec, 'gold' if stars == 3 else 'cleared')
    claim_finish(ui, spec, 'cleared', new=False)
    ui._mg_stars, ui._mg_stars_before = None, stars
    if stars < 3 or record.race_finish(target):
        return FAILED
    ui._mg_stars = 3
    return DONE
