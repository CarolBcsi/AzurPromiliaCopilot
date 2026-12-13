"""PL20316: reach the isolated two-triangle shelf from a dry takeoff south of the camp."""

import math
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.chest.chest import CHEST_INTERACTIONS
from tasks.chest.indicator import chest_indicators, indicator_position
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.photo import _terrace_glide
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.keywords import WorldInteraction_23
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.world.world import DONE, FAILED

ORIGIN = (127.11, 351.07)
LAUNCH = (129.15, 346.2)
PERCH = (129.15, 352.35)


def _read(ui, plane, deadline, *, air=False):
    frame = ui.device.image
    if (time.monotonic() >= deadline or getattr(frame, 'shape', None) != (720, 1280, 3)
            or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui._mg_is_challenge_hud()
            or ui.is_flying() != air or (not air and ui.is_mounted()) or ui.is_field_combat()
            or ui.is_auto_fighting() or ui.is_combo() or enemy_bars(frame)):
        return None
    fix = ui.minimap.update(frame, rotation=not air)
    if (not fix.local or fix.plane != plane or fix.position is None or fix.camera is None
            or fix.similarity < .68 or fix.inlier < .42 or _protected(ui) or _close_plate(frame)):
        return None
    return fix


def _pair(ui, plane, deadline, check):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=3)):
        fix = _read(ui, plane, deadline)
        if fix is None:
            return None
        point = check(fix)
        if point is None:
            return None
        view = ui.device.image[120:540:8, 240:1060:8].tobytes()
        if previous is not None:
            last, old, sample = previous
            if (math.dist(last.position, fix.position) > .35 or abs(angle_diff(last.camera, fix.camera)) > 6.
                    or math.dist(old, point) > 8.):
                return None
            if sample != view:
                return fix
        previous = fix, point, view
    return None


def _survey(ui, spec, walk, start, reward):
    """The wall intersects the walk mesh. Allow only the measured short gap on departure."""
    mesh = walk.mesh
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    lower = mesh._bucket_candidates(start, .95)
    if not lower or any(mesh.tags[t] == WATER_TAG or abs(mesh.height(t, mesh._nearest_point(t, start)) - 230.64) > .4
                        for _, t in lower):
        return None
    route = mesh.route(start, reward[:2], heights=(230.64, reward[2]), radius=1.4)
    if route.status != 'no_route' or route.reason != 'graph':
        return None
    line = walk.line(start, LAUNCH)
    if (line.water or line.steep or line.is_blocked or ui.nav_gate_at(spec.plane, start)
            or not ui.nav_flight_clear_of_gates(spec.plane, start, LAUNCH)):
        return None
    prev = 230.64
    for p in _samples(start, LAUNCH, .2):
        y = _floor(mesh, p)
        if (y is None and math.dist(p, start) < .95
                and not any(mesh.contains(t, p) for t in mesh.candidates(p))):
            continue
        if y is None or abs(y - prev) > .45:
            return None
        prev = y
    if abs(prev - 229.77) > .5 or not _clear_pad(walk, LAUNCH, prev):
        return None
    top = _floor(mesh, PERCH)
    if top is None or abs(top - reward[2]) > .3:
        return None
    for i in range(16):
        a = i * math.tau / 16
        p = PERCH[0] + .55 * math.sin(a), PERCH[1] + .55 * math.cos(a)
        y = _floor(mesh, p)
        if y is None or abs(y - top) > .25:
            return None
    return prev, top


def _cross(ui, spec, walk, low, top, deadline):
    plane = spec.plane
    mesh = walk.mesh

    def at_launch(fix):
        floor = _floor(mesh, fix.position)
        if floor is not None and abs(floor - low) <= .5 and math.dist(fix.position, LAUNCH) <= 1.:
            return fix.position
        return None

    fix = _pair(ui, plane, deadline, at_launch)
    if fix is None or not ui.camera_set(bearing(fix.position, PERCH), threshold=6, trials=4):
        return False
    fix = _pair(ui, plane, deadline, at_launch)
    if fix is None or abs(angle_diff(bearing(fix.position, PERCH), fix.camera)) > 9.:
        return False
    # A true flyer can carry the hero's facing through the climb. Face the
    # shelf before mounting and verify it independently of the camera.
    heading = bearing(fix.position, PERCH)
    if fix.rotation is None or abs(angle_diff(heading, fix.rotation)) > 10.:
        walk_pulse(ui.device, heading - fix.camera - GotoController.CONE_OFFSET, 80)
        ui._mg_settle(.45)
        fix = _pair(ui, plane, deadline, at_launch)
        if fix is None:
            return False
    here = fix.position
    heading = bearing(here, PERCH)
    if (fix.rotation is None or abs(angle_diff(heading, fix.rotation)) > 12.
            or abs(angle_diff(heading, fix.camera)) > 10. or ui.nav_gate_at(plane, here)
            or ui._nav_target_has_roof(plane, here, height=low) or not ui.nav_fly_allowed(plane)):
        return False
    ui.nav_height_set(_floor(mesh, here), here)
    if (not _clear_flight(ui, plane, mesh, here, PERCH, top)
            or not ui._should_fly_shortcut(here, PERCH, None, walk=walk, height=top)
            or deadline - time.monotonic() < 20.):
        return False
    logger.info(f'T12 pl=20316: short flight from {here} to the chest shelf at {PERCH}')
    if not ui.fly_takeoff(climb_s=(top - low + 2.4) / 3.8, heading=heading):
        return False
    try:
        for _ in ui.loop(skip_first=False, timeout=Timer(3., count=1)):
            air = _read(ui, plane, deadline, air=True)
            if (air is None or math.dist(air.position, PERCH) > 7.
                    or not ui.nav_flight_clear_of_gates(plane, air.position, PERCH)):
                return False
            direction, duration = _terrace_glide(mesh, air, (*PERCH, top))
            if duration:
                walk_pulse(ui.device, direction, duration)
            return True
        return False
    finally:
        ui.fly_land(dismount=True, quick=True, drop_height=2.4)


def claim_perch(ui, spec, here, reward, deadline):
    """One quiet return only. Reaching the shelf cannot establish that the chest opened."""
    plane = spec.plane
    if (spec.id != 20316 or spec.type != 12 or plane != 101000 or spec.is_three_star or game_lang() != 'cn'
            or spec.forbid_mount or spec.forbid_fly or not ui._has_nav_context() or math.dist(here, ORIGIN) > .35
            or ui.nav_fly_has_stamina is not False or plane not in ui._fly_plane_confirmed_set()
            or not ui.collectible_flight_enabled(plane) or not ui.nav_fly_allowed(plane)
            or deadline - time.monotonic() < 55.):
        return FAILED
    groups = spec.objects_by_spawner(99010, 99016)
    chests = spec.objects_by_spawner(50030)
    if (len(groups) != 1 or groups[0].expand_id != 6341 or len(chests) != 1
            or reward != spec.object_world_pos(chests[0]) or math.dist(reward, (128.3, 352.48, 233.391)) > .05):
        return FAILED

    from tasks.explore.minigames.camp_chest import linked_lid

    chain = None

    def below(fix):
        nonlocal chain
        if math.dist(fix.position, ORIGIN) > .35 or ui.interact_rows(CHEST_INTERACTIONS):
            return None
        markers = chest_indicators(ui)
        if len(markers) != 1 or markers[0].side or markers[0].distance != 2:
            return None
        marker = markers[0]
        projected = indicator_position(marker, fix.position, fix.camera + GotoController.CONE_OFFSET)
        if projected and math.dist(projected, reward[:2]) <= .55 and 270 <= marker.point[1] <= 330:
            linked = linked_lid(ui.device.image, marker)
            if linked:
                view = ui.device.image[120:540:8, 240:1060:8].tobytes()
                if chain and view != chain[0] and math.dist(marker.point, chain[1]) <= 8.:
                    logger.info('T12 pl=20316: chains visible on the upper chest, no flight')
                    return None
                chain = view, marker.point
            else:
                chain = None
            return marker.point
        return None

    fix = _pair(ui, plane, deadline, below)
    if fix is None:
        return FAILED
    walk = ui.nav_walk(plane)
    heights = _survey(ui, spec, walk, fix.position, reward)
    if not heights:
        return FAILED
    low, top = heights
    if (not ui._mg_move_to(plane, (*LAUNCH, low), threshold=.55, allow_fly=False, speed='walk', timeout=9.)
            or not _cross(ui, spec, walk, low, top, deadline)):
        return FAILED

    def on_shelf(fix):
        floor = _floor(walk.mesh, fix.position)
        if (floor is None or abs(floor - top) > .4 or math.dist(fix.position, reward[:2]) > 1.7
                or ui.nav_gate_at(plane, fix.position)):
            return None
        return fix.position

    def opening(fix):
        if on_shelf(fix) is None:
            return None
        rows = ui.interact_rows(CHEST_INTERACTIONS)
        if (len(rows) != 1 or rows[0].matched_keyword != WorldInteraction_23
                or rows[0].ocr_text != WorldInteraction_23.cn or math.dist(rows[0].center, (809, 364)) > 10.):
            return None
        return rows[0].center

    landed = _pair(ui, plane, deadline, on_shelf)
    if landed is None:
        return FAILED
    if not ui.interact_rows(CHEST_INTERACTIONS) and math.dist(landed.position, reward[:2]) > .45:
        ui.camera_set(bearing(landed.position, reward), threshold=12, trials=2)
    if (_pair(ui, plane, deadline, opening) is not None
            and ui.interact_until_gone(CHEST_INTERACTIONS, wait=1., taps=1, settle=.6)):
        ui.chest_count += 1
        return DONE
    return FAILED
