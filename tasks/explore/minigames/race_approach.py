"""Approach the exposed race sign on PL10107 from inside its upper ledge."""
import math
from dataclasses import replace

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.walk import load_walk


def _applies(spec):
    if (not spec or spec.id != 10107 or game_lang() != 'cn' or spec.plane != 100000 or spec.type != 2
            or spec.forbid_fly or spec.forbid_mount or spec.parsed_params().get('MountType') != '1'):
        return False
    signs = spec.objects_by_tag('entrance')
    return (len(signs) == 1 and signs[0].spawner == 6040100
            and spec.object_world_pos(signs[0]) == spec.pos)


def _upper(mesh, point, height):
    """Keep dry ground at the expected height, with nothing above it."""
    layers = [t for t in mesh.candidates(point) if mesh.contains(t, point)]
    if not layers:
        return False
    top = max(layers, key=lambda t: mesh.height(t, point))
    return mesh.tags[top] != WATER_TAG and abs(mesh.height(top, point) - height) <= 2.


def _walk_in(walk, here, height, sign):
    """Require a short directed route and dry ground under the actual walk."""
    line = walk.line(here, sign[:2])
    if line.is_blocked or line.water or line.steep:
        return False
    mesh = walk.mesh
    route = mesh.route(here, sign[:2], heights=(height, sign[2]), radius=.6)
    if (route.status != 'mesh' or not route.points or any(hasattr(q, 'kind') for q in route.points)
            or math.dist(route.points[-1], sign[:2]) > .6):
        return False
    if walk.length(here, route.points) > math.dist(here, sign[:2]) + .8:
        return False
    return all(_upper(mesh, p, sign[2]) for p in _samples(here, sign[:2], .4))


def race_route_target(target):
    """Use a dry approach with room for dismount drift. Retain the sign's route key."""
    spec = minigame_spec(target.ref)
    if not _applies(spec) or target != spec.to_route_target():
        return target
    walk = load_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return target
    x, z, y = spec.pos
    # 16:15:46: the inbound fix (-123.5,655.8) had only the 107.76m
    # valley. At the 145m sign the two layers overlap. A 2.2m overshoot
    # left the reported landing just 0.1m from another ambiguous patch.
    if (not _upper(mesh, target.position, y)
            or not any(mesh.contains(t, target.position) and mesh.height(t, target.position) < y - 20.
                       for t in mesh.candidates(target.position))):
        return target
    # The north-west shoulder has a single walkable floor for the last
    # 1.5m of landing error and upper ground over the larger flight circle.
    for angle in (140, 135, 130):
        a = math.radians(angle)
        p = x + 4. * math.cos(a), z + 4. * math.sin(a)
        height = _floor(mesh, p)
        if height is None or abs(height - y) > 1.5:
            continue
        if not _walk_in(walk, p, height, spec.pos):
            continue
        for i in range(16):
            theta = math.tau * i / 16
            edge = p[0] + 3. * math.cos(theta), p[1] + 3. * math.sin(theta)
            if not all(_upper(mesh, q, y) and (math.dist(q, p) > 1.51 or _floor(mesh, q) is not None)
                       for q in _samples(p, edge, .51)):
                break
        else:
            return replace(target, position=p, height=height)
    return target


def brake_at_race_pad(ui, stop):
    """Keep the last approach to the PL10107 landing free of fast mount dashes."""
    target = getattr(stop, 'target', None)
    if (getattr(target, 'ref', None) != 10107 or target.plane != 100000 or target.position != stop.position
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return False
    spec = minigame_spec(target.ref)
    if not _applies(spec):
        return False
    original = spec.to_route_target()
    return (target != original and target == race_route_target(original)
            and not ui.nav_gate_at(spec.plane, target.position)
            and not ui.nav_gate_at(spec.plane, original.position)
            and ui.nav_flight_clear_of_gates(spec.plane, target.position, original.position))


def approach_race_sign(ui, spec):
    """True also means a normal ground arrival. Only stage a verified free flyer."""
    if (not _applies(spec) or ui.nav_fly_has_stamina is not False
            or not ui.nav_fly_plane_allowed(plane=spec.plane)):
        return True
    original = spec.to_route_target()
    pad = race_route_target(original)
    here = ui.minimap.position
    if pad == original or here is None or math.dist(here, pad.position) > 2.5:
        return True
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return False
    if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui._mg_is_challenge_hud():
        return False
    ui._mg_dismount()
    last = None
    for _ in ui.loop(skip_first=False, timeout=4.):
        if (not ui.is_in_main() or ui.is_mounted() or ui.is_flying() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat() or ui._mg_is_challenge_hud()):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        here = fix.position
        if (here is None or not fix.local or fix.plane != spec.plane or fix.similarity < .68 or fix.inlier < .42):
            last = None
            continue
        # A cached landing height may be the planned endpoint. Require
        # an unambiguous mesh floor at the observed position as well.
        height = _floor(mesh, here)
        if height is None or abs(height - pad.height) > 1. or math.dist(here, pad.position) > 2.5:
            return False
        if last is None or math.dist(last, here) > .35:
            last = here
            continue
        if (not ui.nav_flight_clear_of_gates(spec.plane, here, original.position)
                or not _walk_in(walk, here, height, spec.pos)):
            return False
        # Stop just inside the ordinary 1.8m interaction check. A run
        # through the marker can go over the south-east edge of the ledge.
        logger.info(f'T02 pl={spec.id}: walk from upper ledge {here}, floor={height:.1f}m')
        return ui._mg_move_to(spec.plane, spec.pos, threshold=1.5, speed='walk', allow_fly=False, timeout=8.)
    return False
