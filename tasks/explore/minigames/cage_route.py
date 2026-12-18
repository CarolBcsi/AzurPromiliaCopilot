"""Keep T28 arrivals on the cage floor at bridges and cliff edges."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import Waypoint
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.target import select_targets

# PL11010, west of the lower passage. Both centres and all sixteen
# samples on each 2.25 m landing circle have a dry walk to the cage.
PASSAGE_PADS = ((-91., 354.5), (-91., 354.))
# At (-86.61, 354.27) we were only .74 m short of the first bend,
# but the next straight segment already crossed a blocked grid cell.
PASSAGE_BENDS = ((-85.91, 354.51), (-77.11, 352.19))


def _samples(a, b, step):
    n = max(1, math.ceil(math.dist(a, b) / step))
    for i in range(1, n + 1):
        yield a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n


def _floor(mesh, point):
    """A minimap fix cannot distinguish the bridge at 161.93 m from the valley at 140.24 m."""
    layers = [t for t in mesh.candidates(point) if mesh.contains(t, point)]
    if not layers or any(mesh.tags[t] == WATER_TAG for t in layers):
        return None
    heights = [float(mesh.height(t, point)) for t in layers]
    if max(heights) - min(heights) > .75:
        return None
    return heights[0]


def prefer_cage_walk(ui, stop, via) -> bool:
    """Keep the short ground route to PL20401 when the flight would end at the waterfall lip."""
    target = stop.target
    if (not via or target.ref != 20401 or target.spawner != 28 or target.position != stop.position
            or getattr(ui, '_last_fly_lip_target', None) or ui.nav_flying or any(hasattr(p, 'kind') for p in via)):
        return False
    spec = minigame_spec(target.ref)
    if (target.plane != spec.plane or stop.position != spec.pos[:2] or target.height != spec.pos[2]
            or ui.minimap.plane != target.plane or ui.minimap.position is None):
        return False
    here = ui.minimap.position
    distance = math.dist(here, stop.position)
    if not 15. <= distance <= 90. or math.dist(via[-1], stop.position) > ui.route_threshold(stop):
        return False
    walk = ui.nav_walk(target.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    height, tracked = _floor(mesh, here), ui.nav_height_here(here)
    if height is None or (tracked is not None and abs(height - tracked) > 2.):
        return False

    # The 69 m shortcut carried 3.9 m past the cage onto the 231.6 m shelf.
    # A horizontal arrival 2.51 m away was still 8.7 m below the rescue.
    beyond = tuple(b + (b - a) * 4. / distance for a, b in zip(here, stop.position))
    for point in _samples(stop.position, beyond, .5):
        floor = _floor(mesh, point)
        if floor is None or abs(floor - target.height) > 1.25:
            break
    else:
        return False

    # The last few points inside the arrival radius may have been pruned by
    # _cage_approach. Verify the complete directed path, including those bends.
    plan = walk.plan(here, stop.position, radius=ui.route_threshold(stop), heights=(height, target.height))
    if (plan.status != 'mesh' or plan.points[:len(via)] != list(via)
            or plan.points[-1] != stop.position or walk.length(here, plan.points) > 90.):
        return False
    for end in plan.points:
        if hasattr(end, 'kind') or not ui.nav_flight_clear_of_gates(target.plane, here, end):
            return False
        line = walk.line(here, end)
        if line.is_blocked or line.water or line.steep:
            return False
        for point in _samples(here, end, .75):
            floor = _floor(mesh, point)
            if floor is None or abs(floor - height) > .85:
                return False
            height = floor
        here = end
    return abs(height - target.height) <= 1.25


# PL20401: even on the ground the final run went from z=152.9 to
# z=160.3, then reported arrival at (-119.23, 157.83) off the mesh.
# Approach from the inland side so both the cage and trigger are in reach.
WATERFALL_BANK = (-123.9, 144.6)
WATERFALL_STEPS = ((-123.9, 150.5), (-122.1, 153.25))


def _bank_leg(ui, target, walk, start, end):
    if not ui.nav_flight_clear_of_gates(target.plane, start, end):
        return None
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return None
    mesh = walk.mesh
    height = _floor(mesh, start)
    if height is None:
        return None
    y = height
    for point in _samples(start, end, .35):
        floor = _floor(mesh, point)
        if floor is None or abs(floor - y) > .45 or abs(floor - target.height) > 3.:
            return None
        y = floor
    route = mesh.route(start, end, heights=(height, y), radius=.65)
    if route.status != 'mesh' or route.points != [end]:
        return None
    return y


def _approach_bank(ui, route_walk, via, height):
    """Keep the original navigation and interrupt handlers. Brake before the final bend."""
    from tasks.map.route.planner import RouteStop

    # 19:56:18. A dash 9.9m out reached (-125.03,145.51) and
    # coasted another 4m before the first stationary observation.
    # World.route_walk uses STOP_THRESHOLD + 1 for the run-to-walk
    # handoff. Keep the exact 1.5m arrival check on the walking leg.
    settings = {'NAV_DASH': False, 'map_mount': False, 'STOP_THRESHOLD': max(7., ui.STOP_THRESHOLD)}
    original = {key: vars(ui)[key] for key in settings if key in vars(ui)}
    try:
        for key, value in settings.items():
            setattr(ui, key, value)
        return route_walk(via, RouteStop(WATERFALL_BANK, 'via'), threshold=1.5, height=height)
    finally:
        for key in settings:
            if key in original:
                setattr(ui, key, original[key])
            else:
                vars(ui).pop(key, None)


def walk_waterfall_entry(ui, via, stop, route_walk):
    """Finish the verified southern ground approach at walking speed, short of the cliff."""
    from module.base.lang import game_lang
    from tasks.explore.minigames.cage_waterfall import walk_bank_steps

    target = stop.target
    if (target.ref != 20401 or game_lang() != 'cn' or len(via) < 2 or any(hasattr(p, 'kind') for p in via)
            or math.dist(via[-2], (-122.77, 126.99)) > .4 or math.dist(via[-1], (-119.16, 151.2)) > .4):
        return route_walk(via, stop)
    spec = minigame_spec(20401)
    if (target != spec.to_route_target() or stop.position != target.position or ui.minimap.plane != target.plane
            or ui.NAV_FLY or ui.nav_flying):
        return 'stuck'
    triggers = spec.objects_by_tag('trigger02')
    if len(triggers) != 1 or triggers[0].spawner != 6040030:
        return 'stuck'
    trigger = spec.object_world_pos(triggers[0])[:2]
    walk = ui.nav_walk(target.plane)
    if not walk or walk.mesh is None or walk.mesh.tags is None or walk.mesh.vertex_y is None:
        return 'stuck'
    bank_y = _bank_leg(ui, target, walk, via[-2], WATERFALL_BANK)
    if bank_y is None or not _clear_pad(walk, WATERFALL_BANK, bank_y):
        return 'stuck'
    logger.info('T28 pl=20401: brake on the inland bank before the waterfall')
    outcome = _approach_bank(ui, route_walk, via[:-1], bank_y)
    if outcome != 'arrive':
        return outcome
    ui._mg_dismount()
    here = walk_bank_steps(ui, target, walk)
    fought = False
    for bout in range(3):
        if here != 'combat':
            break
        fought = True
        # 06:23:32 and 21:50:23: the cage guards come out to the bank and attack, before the
        # rescue objectives show. Fight them here, then take the checked bank steps again.
        # 14:13:22: after a won bout another guard's bar showed by the cage. Fight again, locked on.
        if _fight_at_bank(ui, spec, walk, bank_y, provoke=bool(bout)) not in ('win', 'none'):
            return 'stuck'
        if _approach_bank(ui, route_walk, [], bank_y) != 'arrive':
            return 'stuck'
        ui._mg_dismount()
        here = walk_bank_steps(ui, target, walk)
    if here in ('stuck', 'timeout') and _bank_finish_ok(ui, target, walk, bank_y, trigger, fought):
        # 23:20:04 (after a won bank fight) and 21:06:36 (no fight): the hand-pulsed bank steps stopped 'stuck'
        # 7-8 m short of the trigger on the same bank, one of their many reading checks refusing a frame.
        # Finish with the navigator at walking speed from a confident fix on the bank.
        position = ui.minimap.position
        if position is not None:
            logger.info(f'T28 pl=20401: bank steps {here} at {position}, walking to the trigger')
            ui._mg_move_to(target.plane, (*trigger, bank_y), speed='walk', threshold=1.5, allow_fly=False,
                           timeout=15.)
            here = ui.minimap.position or here
    if isinstance(here, str):
        return here
    # 11:58:51: the navigator finish arrived 1.15 m from the trigger but 4.4 m from the stop point, and the leg
    # ended 'stuck'. The rescue starts at the trigger: being there is the arrival.
    if math.dist(here, trigger) <= 3.6 and (fought or math.dist(here, stop.position) <= ui.route_threshold(stop)):
        return 'arrive'
    return 'stuck'


def _bank_finish_ok(ui, target, walk, bank_y, trigger, fought):
    """Real dangers only: a popup, flight, a special kibo or a close wild kibo, an unknown or far position."""
    if getattr(getattr(ui, 'device', None), 'image', None) is None:
        return False
    if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.field_special_kibo() is not None
            or _close_plate(ui.device.image)):
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    here = getattr(fix, 'position', None)
    if (here is None or not getattr(fix, 'local', False) or fix.plane != target.plane
            or not (fix.similarity >= .68 and fix.inlier >= .42) or ui.nav_gate_at(target.plane, here)
            or not ui.nav_flight_clear_of_gates(target.plane, here, trigger) or ui.field_kibo_plates()
            or here[1] >= target.position[1]):
        return False
    tracked = ui.nav_height_here(here)
    if tracked is None or abs(tracked - bank_y) > 3.:
        return False
    if not fought and (ui.is_mounted() or getattr(ui, 'is_world_dead', lambda: False)()):
        return False
    return math.dist(here, trigger) <= 12. and _bank_layer(walk.mesh, here, bank_y)


def _bank_layer(mesh, point, bank_y):
    """A dry walk layer at the bank's level, ignoring overhangs above it."""
    layers = [t for t in mesh.candidates(point) if mesh.contains(t, point)
              and bank_y - 3. <= float(mesh.height(t, point)) <= bank_y + 6.]
    return bool(layers) and not any(mesh.tags[t] == WATER_TAG for t in layers)


def _fight_at_bank(ui, spec, walk, bank_y, provoke=False):
    """Fight what attacks on the PL20401 bank, stopping only if it leaves the bank level or passes the cage."""
    from tasks.explore.minigames.escort import _CageBoundary

    guard = spec.object_world_pos(spec.objects_by_tag('group01')[0])
    cage = spec.pos
    previous = getattr(ui.minimap, 'observer', None)

    def observe(image, fix):
        if previous is not None:
            previous(image, fix)
        # Skill effects can throw a single fix far off: only a confident fix can end the fight.
        if not fix.local or fix.position is None or fix.similarity < .68 or fix.inlier < .42:
            return
        # 08:10:05: after 46 s the fight was at (-125.1, 130.6), 18.7 m from the guards but on the
        # same bank (243.0 m) the approach had just walked. Stop on a drop off the bank, on water,
        # past the gorge side of the cage, or beyond the approach.
        # 10:17:33: the bank rises to 246.2 m south-west of the steps; only a drop below it counts.
        # 12:03:59: at (-129.3, 160.3) the bank (241.6 m) lies under an overhang (257.9 m). Any dry
        # layer from 3 m below the bank to 6 m above it is still the bank.
        # 05:46:18: a confident fix 8 m east of the steps, off the bank layer, ended a fight the character was
        # winning. A fight below the bank is still a fight; after it the bank approach is walked again.
        # Next to the cage the bank ends in the gorge (the floor below it at 231.6 m): stop there.
        reason = ('off the bank by the gorge' if math.dist(fix.position, cage[:2]) < 6.
                  and not _bank_layer(walk.mesh, fix.position, bank_y)
                  else 'over 30 m from the guards' if math.dist(fix.position, guard[:2]) > 30.
                  else 'past the gorge side' if fix.position[1] > cage[1] + 7.5 else None)
        if reason:
            logger.info(f'T28 pl={spec.id}: bank fight at {fix.position} (sim {fix.similarity:.2f}): {reason}')
            raise _CageBoundary

    logger.info(f'T28 pl={spec.id}: guards on the bank, fighting before the bank steps')
    ui.minimap.observer = observe
    try:
        return ui.field_fight(provoke=provoke, timeout=90, shiny_action='abort')
    except _CageBoundary:
        ui.device.screenshot_interval_set()
        logger.info(f'T28 pl={spec.id}: the bank fight left the guard area, stopping')
        return 'boundary'
    finally:
        ui.minimap.observer = previous


def _clear_pad(walk, point, height):
    # The approach must tolerate some horizontal drift before dismounting.
    for i in range(16):
        angle = math.tau * i / 16
        edge = point[0] + 2.25 * math.sin(angle), point[1] + 2.25 * math.cos(angle)
        line = walk.line(point, edge)
        if line.is_blocked or line.water or line.steep:
            return False
        for sample in _samples(point, edge, .8):
            floor = _floor(walk.mesh, sample)
            if floor is None or abs(floor - height) > 1.25:
                return False
    return True


def _level_passage_pad(mesh, point, height):
    """Use the flight controller's cliff check, including the ground below the bridge."""
    from tasks.map.control.control import _surface_height

    # At (-89.70, 355.03) the floor was 162.68 m, with 141.07 m ground
    # in the 4 m neighbourhood. The 06:10 approach circled it until timeout.
    levels = [_surface_height(mesh, t, point) for t in mesh.candidates(point, radius=4.)]
    return bool(levels) and all(math.isfinite(y) and y >= height - 3. for y in levels)


def _clear_flight(ui, plane, mesh, start, pad, height):
    if ui.nav_gate_at(plane, pad) or not ui.nav_flight_clear_of_gates(plane, start, pad):
        return False
    profile = ui.nav_flight_profile(plane, start, pad, height)
    if any(v is None or not math.isfinite(v) for v in profile):
        return False
    _, _, peak = profile
    # The common flight profile excludes distant overhead layers. From the
    # northern node the nearest lip is behind a 193 m ridge but the profile
    # only plans to 170 m. Never request a custom climb to clear that gap.
    for point in _samples(start, pad, 1.5):
        if any(mesh.contains(t, point) and mesh.height(t, point) > peak for t in mesh.candidates(point)):
            return False
    return True


def _segment_height(ui, walk, here, end, height, target):
    """Follow the continuous floor below the roof, rejecting jumps to a different layer."""
    if hasattr(end, 'kind') or not ui.nav_flight_clear_of_gates(target.plane, here, end):
        return None
    line = walk.line(here, end)
    if line.is_blocked or line.water or line.steep:
        return None
    mesh = walk.mesh
    for point in _samples(here, end, .75):
        levels = [float(mesh.height(t, point)) for t in mesh.candidates(point)
                  if mesh.contains(t, point) and mesh.tags[t] != WATER_TAG]
        if not levels:
            return None
        nearest = min(levels, key=lambda y: abs(y - height))
        if abs(nearest - height) > .85 or abs(nearest - target.height) > 5.:
            return None
        height = nearest
    return height


def _walk_in(ui, walk, start, height, target):
    """Return only the checked ground path from the landing to the cage."""
    plan = walk.plan(start, target.position, radius=4.6, heights=(height, target.height))
    if plan.status not in ('mesh', 'straight') or not plan.points or walk.length(start, plan.points) > 48.:
        return []
    here = start
    for end in plan.points:
        height = _segment_height(ui, walk, here, end, height, target)
        if height is None:
            return []
        here = end
    return plan.points if math.dist(here, target.position) <= 3.6 and abs(height - target.height) <= 2. else []


def _passage_neighbour(ui, walk, target, origin, height, fix):
    """Only accept a neighbouring fix with two clear, reversible, level connections."""
    first, doorway = PASSAGE_BENDS
    if (fix is None or not fix.local or fix.plane != target.plane or fix.position is None
            or not (fix.similarity >= .85 and fix.inlier >= .5)
            or not math.dist(fix.position, first) <= 1. or ui.nav_gate_at(target.plane, fix.position)):
        return False
    p = fix.position
    y = _segment_height(ui, walk, origin, p, height, target)
    tracked = ui.nav_height_here(p)
    if y is None or tracked is None or not abs(y - 161.95) <= .25 or not abs(y - tracked) <= 1.25:
        return False
    end_y = _segment_height(ui, walk, p, doorway, y, target)
    if end_y is None or not abs(end_y - 161.925) <= .2:
        return False
    for a, b, low, high in ((origin, p, height, y), (p, doorway, y, end_y)):
        reverse = _segment_height(ui, walk, b, a, high, target)
        if reverse is None or not abs(reverse - low) <= .15:
            return False
        # 16:57:19: the fix at (-85.3,354.9) was on the bridge.
        # A nearby 140.6 m floor, a link or a detour cannot replace it.
        # 07:50:48: the brake left the player .55 m past the bend at (-85.4, 354.3). Both routes then
        # turn at the bend corner itself; that corner is the passage, not a detour.
        for src, dst, levels in ((a, b, (low, high)), (b, a, (high, low))):
            route = walk.mesh.route(src, dst, heights=levels, radius=.1)
            if (route.status != 'mesh' or not route.points or route.points[-1] != dst
                    or any(hasattr(q, 'kind') for q in route.points)
                    or any(math.dist(q, first) > 1. for q in route.points[:-1])):
                return False
    return True


def _confirm_passage_turn(ui, walk, target, origin, height):
    """The stop request has already released the joystick. Check the actual coast before turning."""
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(3., count=3)):
        frame = ui.device.image
        if (getattr(frame, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.nav_riding or ui.nav_flying or ui.is_mounted() or ui.is_flying() or ui.is_field_combat()
                or ui.is_combo() or ui.is_auto_fighting() or ui.joystick.is_down or enemy_bars(frame)
                or _protected(ui) or _close_plate(frame)):
            return None
        fix = ui.minimap.update(frame, rotation=False)
        if not _passage_neighbour(ui, walk, target, origin, height, fix):
            previous = None
            continue
        scene = frame[120:540:8, 240:1060:8]
        if (previous and math.dist(previous[0], fix.position) <= .23
                and np.count_nonzero(cv2.absdiff(scene, previous[1]).max(axis=2) > 20) >= 8):
            return fix
        previous = fix.position, scene.copy()
    return None


def walk_to_covered_cage(ui, stop):
    """PL11010: brake at the doorway before turning into the lower passage."""
    target = stop.target
    here = ui.minimap.position
    if (target.ref != 11010 or target != minigame_spec(11010).to_route_target() or stop.position != target.position
            or ui.minimap.plane != target.plane or here is None or ui.nav_riding or ui.nav_flying):
        return 'stuck'
    walk = ui.nav_walk(target.plane)
    if not walk or walk.mesh is None:
        return 'stuck'
    height, tracked = _floor(walk.mesh, here), ui.nav_height_here(here)
    if height is None or tracked is None or abs(height - tracked) > 1.25:
        return 'stuck'
    path = _walk_in(ui, walk, here, height, target)
    if not path:
        return 'stuck'
    # Running passed the 1.15 m doorway at (-77.1,352.2) by 7.6 m,
    # then the obstacle replan circled a grid point until timeout.
    checks = [check for check, _ in ui.world_interrupts()]
    logger.info(f'T28 pl=11010: walking the lower passage from {here}, y={height:.1f}')
    with ui.joystick:
        for index, end in enumerate(path):
            if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or _protected(ui) or _close_plate(ui.device.image):
                return 'stuck'
            y = _segment_height(ui, walk, here, end, height, target)
            if y is None:
                return 'stuck'
            radius = .4 if end in PASSAGE_BENDS else 1.15
            first = (index == 0 and tuple(path[:2]) == PASSAGE_BENDS and game_lang() == 'cn')
            initial = getattr(ui.minimap, 'result', None)

            def brake_at_passage():
                # _goto checks expected ends before locating its new frame.
                # Use the last fix to brake only. Never count that fix towards arrival.
                recent = getattr(ui.minimap, 'result', None)
                return (recent is not initial and _passage_neighbour(ui, walk, target, here, height, recent))

            wp = Waypoint(end, speed='walk', threshold=radius, height=y, precise=True,
                          expected_end=[*checks, brake_at_passage] if first else checks)
            result = ui._goto(wp, end=True)
            if first and result == ['brake_at_passage']:
                fix = _confirm_passage_turn(ui, walk, target, here, height)
                if fix is None:
                    return 'stuck'
                logger.info(f'T28 pl=11010: both sides of the first bend clear at {fix.position}')
            elif result != ['arrive']:
                if result in (['is_world_combat'], ['combat']):
                    return 'combat'
                if result == ['is_world_dead']:
                    ui.handle_world_dead()
                return result[-1] if result and result[-1] in ('lost', 'timeout') else 'stuck'
            else:
                fix = ui.minimap.result
                if (not fix.local or fix.plane != target.plane or fix.position is None or fix.similarity < .68
                        or fix.inlier < .42 or math.dist(fix.position, end) > wp.threshold):
                    return 'stuck'
            next_height = _segment_height(ui, walk, here, fix.position, height, target)
            tracked = ui.nav_height_here(fix.position)
            if next_height is None or tracked is None or not all(map(math.isfinite, (next_height, tracked))):
                return 'stuck'
            if abs(next_height - tracked) > 1.25:
                if (game_lang() != 'cn' or index != 1 or len(path) <= 2 or tuple(path[:2]) != PASSAGE_BENDS
                        or end != PASSAGE_BENDS[1]):
                    return 'stuck'
                from tasks.explore.minigames.cage_doorway import recheck_doorway

                checked = recheck_doorway(ui, target, walk, here, height, fix, path[2])
                if not checked:
                    return 'stuck'
                here, height = checked
            else:
                here, height = fix.position, next_height
            if math.dist(here, target.position) <= ui.route_threshold(stop) and abs(height - target.height) <= 2.:
                return 'arrive'
    return 'stuck'


def _stable_position(ui, plane):
    last = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=2)):
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.is_field_combat()
                or ui.is_combo() or ui.is_auto_fighting() or enemy_bars(ui.device.image)
                or _protected(ui) or _close_plate(ui.device.image)):
            return None
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.plane != plane or not fix.local or fix.position is None
                or fix.similarity < .68 or fix.inlier < .42):
            last = None
            continue
        if last is not None and math.dist(fix.position, last) <= .35:
            return fix.position
        last = fix.position
    return None


def _approaches(walk, spec, lip):
    """Trace the escort's own ground path outwards to find room to land."""
    start, height, _ = lip
    yield start
    ambush = spec.objects_by_tag('trigger01')
    if len(ambush) != 1:
        return
    goal = spec.object_world_pos(ambush[0])
    route = walk.mesh.route(start, goal[:2], radius=1.5, heights=(height, goal[2]))
    if route.status != 'mesh':
        return
    for end in route.points:
        if hasattr(end, 'kind'):
            return
        for point in _samples(start, end, 2.):
            if math.dist(point, spec.pos[:2]) > 40.:
                return
            yield point
        start = end


def cage_landing(ui, stop):
    """Plan before leaving a known takeoff point. Never launch from an ambiguous failed walk."""
    target = stop.target
    spec = minigame_spec(getattr(target, 'ref', 0) or 0)
    if not spec or spec.type != 28 or spec.is_three_star or spec.forbid_fly or spec.forbid_mount:
        return None
    plane = target.plane
    if (plane != spec.plane or not target.height or target.position != stop.position
            or stop.position != spec.pos[:2] or target.height != spec.pos[2]
            or getattr(ui, '_last_fly_lip_target', None) or ui.nav_fly_has_stamina is not False
            or plane not in ui._fly_plane_confirmed_set() or not ui.collectible_flight_enabled(plane)
            or not ui.nav_fly_allowed(plane) or not ui._nav_target_has_roof(plane, stop.position, height=target.height)
            or ui.nav_gate_at(plane, stop.position)):
        return None
    walk = ui.nav_walk(plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return None
    here = _stable_position(ui, plane)
    if here is None or math.dist(here, stop.position) < 50.:
        return None
    floor = _floor(mesh, here)
    tracked = ui.nav_height_here(here)
    if (floor is None or (tracked is not None and abs(tracked - floor) > 2.)
            or ui._nav_target_has_roof(plane, here, height=floor) or ui.nav_gate_at(plane, here)):
        return None
    lip = ui.world_open_air_lip(plane, stop.position, target.height, radius=3.6)
    if not lip or not lip[2] or abs(lip[1] - target.height) > 4.:
        return None
    hazards = [t.position for t in select_targets(plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
               if math.dist(t.position, stop.position) < 50.]
    passage = target.ref == 11010 and game_lang() == 'cn'
    if passage and target != spec.to_route_target():
        return None
    candidates = PASSAGE_PADS if passage else _approaches(walk, spec, lip)
    for pad in candidates:
        y = _floor(mesh, pad)
        if (y is None or abs(y - target.height) > 4. or any(math.dist(pad, hazard) < 8. for hazard in hazards)
                or (passage and not _level_passage_pad(mesh, pad, y))
                or ui._nav_target_has_roof(plane, pad, height=y) or not _clear_pad(walk, pad, y)
                or not _clear_flight(ui, plane, mesh, here, pad, y) or not _walk_in(ui, walk, pad, y, target)):
            continue
        plan = walk.plan(here, pad, radius=3., heights=(floor, y))
        if plan.ok and ui._should_fly_shortcut(here, pad, plan.points, walk=walk, height=y):
            return pad, y
    return None


def landed_near_cage(ui, target, pad, height):
    """Discard a drift onto the wrong level even if the flight reported arrival."""
    ui._mg_dismount()
    here = _stable_position(ui, target.plane)
    if here is None or math.dist(here, pad) > 2.25 or ui.is_mounted():
        return False
    walk = ui.nav_walk(target.plane)
    if not walk or walk.mesh is None:
        return False
    y = _floor(walk.mesh, here)
    if (y is None or abs(y - height) > 1.25 or ui.nav_gate_at(target.plane, here)
            or not _walk_in(ui, walk, here, y, target)):
        return False
    ui.nav_height_set(y, here)
    return True
