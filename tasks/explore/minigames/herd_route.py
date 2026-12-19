"""Dry approaches to Guagua and the first Dulu in the five-animal meadow."""
import math
from dataclasses import replace

from alasio.base.timer import Timer

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.target import select_targets


def herd_route_target(ui, target):
    """PL20002: retain the original challenge key and its separate NPC interaction."""
    if (target.ref != 20002 or target.plane != 101000 or game_lang() != 'cn'
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return target
    spec = minigame_spec(target.ref)
    if not spec or spec.type != 26 or spec.forbid_fly or spec.forbid_mount or target != spec.to_route_target():
        return target
    npcs = spec.objects_by_tag('npc')
    if len(npcs) != 1 or npcs[0].spawner != 6041161:
        return target
    npc = spec.object_world_pos(npcs[0])
    # 11:49:05: the talk row appeared here. The route marker itself
    # lacks clearance, and a long dismount carried us onto the west roof.
    pad = (393.2, 409.1)
    if (math.dist(pad, npc[:2]) > 2.25 or math.dist(pad, target.position) > 2.
            or any(ui.nav_gate_at(spec.plane, p) for p in (target.position, pad, npc[:2]))):
        return target
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return target
    height = _floor(mesh, pad)
    if (height is None or abs(height - npc[2]) > 1. or abs(height - target.height) > 1.
            or ui._nav_target_has_roof(spec.plane, pad, height=height) or not _clear_pad(walk, pad, height)):
        return target
    hazards = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(pad, other.position) < 8. for other in hazards):
        return target
    # Cover the full 2.6 m T26 stopping circle outside the shared 2.25 m pad.
    for i in range(16):
        angle = math.tau * i / 16
        edge = pad[0] + 2.6 * math.sin(angle), pad[1] + 2.6 * math.cos(angle)
        floor = _floor(mesh, edge)
        line = walk.line(pad, edge)
        if (floor is None or abs(floor - height) > 1. or line.is_blocked or line.water or line.steep
                or not ui.nav_flight_clear_of_gates(spec.plane, pad, edge)):
            return target
    for start, end, levels in ((target.position, pad, (target.height, height)), (pad, npc[:2], (height, npc[2]))):
        line = walk.line(start, end)
        if line.is_blocked or line.water or line.steep or not ui.nav_flight_clear_of_gates(spec.plane, start, end):
            return target
        for point in (start, *_samples(start, end, .4)):
            floor = _floor(mesh, point)
            if floor is None or abs(floor - height) > 1.:
                return target
        route = mesh.route(start, end, heights=levels, radius=.6)
        if route.status != 'mesh' or route.points != [end] or hasattr(route.points[0], 'kind'):
            return target
    return replace(target, position=pad, height=height)


def _herd_start(ui, spec):
    """The dialogue lasts long enough to make the cached arrival fix stale."""
    from tasks.combat.enemy import enemy_bars
    from tasks.explore.minigames.camps import _close_plate, _protected
    from tasks.explore.minigames.dulu import escort_hud

    last = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        if (not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or not escort_hud(ui)
                or ui.is_flying() or ui.is_mounted() or ui.is_field_combat() or ui.is_auto_fighting()
                or ui.is_combo() or enemy_bars(ui.device.image)):
            return None
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if _protected(ui) or _close_plate(ui.device.image):
            return None
        if (not fix.local or fix.plane != spec.plane or fix.position is None
                or fix.similarity < .68 or fix.inlier < .42):
            last = None
            continue
        # Runs 8, 9, 12 ended the dialogue 1.6-2.7 m off; the legs from here are checked below.
        if math.dist(fix.position, (408.9, 1120.5)) > 3.:
            return None
        if last is not None and math.dist(last, fix.position) <= .35:
            return fix.position
        last = fix.position
    return None


def _dry_lane(ui, walk, start, end, obstacles=()):
    from tasks.explore.minigames.dulu import _flank_clearance

    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(walk.plane, start, end):
        return False
    if obstacles and _flank_clearance(start, end, [obj[:2] for obj in obstacles]) < 6.:
        return False
    last = None
    for point in (start, *_samples(start, end, .4)):
        y = _floor(walk.mesh, point)
        if y is None or (last is not None and abs(y - last) > .5):
            return False
        last = y
    return True


def first_herd_approach(ui, spec, ordered, pen):
    """PL20004: go around the northern animal before the water crossing in the south."""
    from tasks.explore.minigames.dulu import _lineup

    if (spec.id != 20004 or spec.type != 26 or spec.plane != 101000 or game_lang() != 'cn'
            or not ui._has_nav_context() or len(ordered) != 5 or spec.objects_by_spawner(6040750, 6021850)):
        return None
    triggers = spec.objects_by_tag('trigger')
    spawns = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    if (len(triggers) != 1 or spec.object_world_pos(triggers[0]) != pen or sorted(spawns) != sorted(ordered)):
        return None
    here = _herd_start(ui, spec)
    if here is None:
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    # The nearest animal's rear target lies in water. The detour at
    # (409.0,1113.1) crossed within 1.3 m of it, scattering the herd.
    # Only the northern animal has a continuous dry lane to the pen.
    lanes = [p for p in ordered if _dry_lane(ui, walk, p[:2], pen[:2])]
    if len(lanes) != 1 or math.dist(lanes[0][:2], (399.78, 1132.6)) > .1:
        return None
    animal = lanes[0]
    side, rear = (407., 1138.), (396.25, 1139.)
    lineup = _lineup(rear, animal, pen)
    if (not lineup or not _dry_lane(ui, walk, rear, lineup)
            or not _dry_lane(ui, walk, lineup, animal[:2]) or not _dry_lane(ui, walk, rear, animal[:2])):
        return None
    # Check both the straight chords and the actual waypoint plan. The
    # controller may skip an intermediate turn when it coasts past one.
    for a, b, radius in ((here, side, 2.), (side, rear, 1.5)):
        if not _dry_lane(ui, walk, a, b, ordered):
            return None
        for i in range(16):
            angle = i * math.tau / 16
            rim = b[0] + radius * math.sin(angle), b[1] + radius * math.cos(angle)
            if not _dry_lane(ui, walk, b, rim):
                return None
        plan = walk.plan(a, b, radius=radius, heights=(_floor(mesh, a), _floor(mesh, b)))
        if plan.status not in ('mesh', 'straight') or not plan.points or plan.points[-1] != b:
            return None
        for step in plan.points:
            if hasattr(step, 'kind') or not _dry_lane(ui, walk, a, step, ordered):
                return None
            a = step
    return animal, (*side, _floor(mesh, side)), (*rear, _floor(mesh, rear))
