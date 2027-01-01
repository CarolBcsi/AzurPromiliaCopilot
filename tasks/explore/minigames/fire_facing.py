"""Open ground at PL20237 and a short facing correction at a fire she stands at with her back to it."""
import math
from dataclasses import replace

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.fire_approach import _clear_approach
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.target import select_targets
from tasks.map.world.world import FAILED, SKIP


def fire_route_target(ui, target):
    """Keep PL20237's identity but approach the covered bowl from the dry northwest terrace."""
    if (target.ref != 20237 or target.plane != 101000
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return target
    spec = minigame_spec(target.ref)
    if not spec or spec.type != 9 or spec.forbid_fly or spec.forbid_mount or target != spec.to_route_target():
        return target
    fires = spec.objects_by_tag('sz')
    if (len(fires) != 5 or fires[0].idx != 0 or spec.object_world_pos(fires[0]) != spec.pos
            or any(o.spawner != 6021522 for o in fires)):
        return target
    # The first bowl is in the cutout below a 288 m roof. The 53-point
    # ground detour timed out 37 m away, still on the 257 m floor.
    pad = (275., 617.)
    if (not 6. <= math.dist(pad, target.position) <= 7. or ui.nav_gate_at(spec.plane, target.position)
            or ui.nav_gate_at(spec.plane, pad)
            or not ui._nav_target_has_roof(spec.plane, target.position, height=target.height)):
        return target
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return target
    height = _floor(mesh, pad)
    if height is None or abs(height - target.height) > .6 or ui._nav_target_has_roof(spec.plane, pad, height=height):
        return target
    hazards = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(obj.position, pad) < 12. for obj in hazards):
        return target
    for i in range(16):
        angle = math.tau * i / 16
        edge = pad[0] + 4. * math.cos(angle), pad[1] + 4. * math.sin(angle)
        line = walk.line(pad, edge)
        if (line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, pad, edge)):
            return target
        for sample in _samples(pad, edge, .5):
            floor = _floor(mesh, sample)
            if floor is None or abs(floor - height) > 1.25:
                return target
    # Only the very end may touch the solid bowl's cutout. Verify the
    # directed path to its actual lip and the straight walk on the way in.
    route = mesh.route(pad, target.position, radius=1.3, heights=(height, target.height))
    if (route.status != 'mesh' or len(route.points) != 1 or hasattr(route.points[0], 'kind')
            or math.dist(route.points[0], target.position) > .4):
        return target
    line = walk.line(pad, target.position)
    if (line.water or line.steep or line.is_blocked
            or not ui.nav_flight_clear_of_gates(spec.plane, pad, target.position)):
        return target
    others = [spec.object_world_pos(o)[:2] for o in fires[1:]]
    for point in _samples(pad, target.position, .4):
        if any(math.dist(point, other) < 1.75 for other in others):
            return target
        y = _floor(mesh, point)
        if (y is None and math.dist(point, target.position) < .4
                and not any(mesh.contains(t, point) for t in mesh.candidates(point))):
            continue
        if y is None or abs(y - target.height) > .6:
            return target
    return replace(target, position=pad, height=height)


# {challenge: (the fire, number of bowls)}. PL20239: a flank manoeuvre moved past the neighbouring pillar. PL10270
# (01-01 13:55): .9 m from the fire for 4 s without a row, and the flank led into a wild kibo
BACK_TO = {20239: (1, 5), 10270: (5, 7)}


def face_fire(ui, spec, node):
    """Make one short turn only. The runner must independently confirm the interaction twice."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    fire, count = BACK_TO.get(spec.id, (None, 0))
    if (spec.type != 9 or spec.plane not in (100000, 101000)
            or node.idx != fire or node.spawner != 6021522 or not ui._has_nav_context()):
        return None
    bowls = spec.objects_by_tag('sz')
    if len(bowls) != count or node not in bowls or ui.minimap.position is None:
        return None
    target = spec.object_world_pos(node)
    if math.dist(ui.minimap.position, target[:2]) > 1.6:
        return None
    others = [spec.object_world_pos(o)[:2] for o in bowls if o != node]
    walk = ui.nav_walk(spec.plane)
    turned = False
    previous = last_view = None
    for _ in ui.loop(skip_first=False, timeout=Timer(9., count=6)):
        image = ui.device.image
        if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or not (ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.78)
                        or ui.appear(MG_SUBMAP_RESTART))
                or ui.is_flying() or ui.is_mounted() or ui.is_field_combat() or ui.is_combo()
                or ui.is_auto_fighting() or enemy_bars(image)):
            return FAILED
        fix = ui.minimap.update(image, rotation=True)
        if _protected(ui) or _close_plate(image):
            return SKIP
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.similarity < .68 or fix.inlier < .42):
            return FAILED
        gap = math.dist(here, target[:2])
        if (not .25 <= gap <= 1.6 or any(math.dist(here, p) < gap + .25 for p in others)
                or not _clear_approach(ui, spec, walk, here, target, others)):
            return FAILED
        view = image[120:540:8, 240:1060:8].tobytes()
        if last_view == view:
            continue
        last_view = view
        if fix.rotation is None or fix.camera is None:
            previous = None
            continue
        direction = bearing(here, target)
        error = abs(angle_diff(direction, fix.rotation))
        stable = (previous is not None and math.dist(previous.position, here) <= .2
                  and abs(angle_diff(previous.rotation, fix.rotation)) < 10.
                  and abs(angle_diff(previous.camera, fix.camera)) <= 10.)
        if turned:
            if error < 80. and stable:
                return 'turned'
            previous = fix if error < 80. else None
            continue
        # Eight frames at (652.74,1174.4) faced 27° while the fire was at
        # 265°. A 2.2 m flank manoeuvre moved past the neighbouring pillar.
        if gap < .6 or error < 110.:
            return None
        if OCR_MG_INTERACT.detect_and_ocr(image):
            return FAILED
        if stable:
            logger.info(f'T09 pl={spec.id}: face fire {node.idx} at {direction:.0f}° from {here}')
            walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, 110)
            ui._mg_settle(.55)
            turned = True
            previous = None
            continue
        previous = fix
    return FAILED
