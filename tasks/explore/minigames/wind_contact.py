"""Recheck the lower wind-chime tent and the upper ledge's investigation prompt in place."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_STRONGHOLD_TREASURE
from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.chest.indicator import chest_indicators
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.marker import completed_marker
from tasks.map.keywords import Teleport
from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import load_map
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.objects import load_objects


def entry_risk(ui):
    """Whether tapping the 调查 row of a wind sign is unsafe now.

    The tap only interacts with the sign. A passive wild kibo near the sign
    (PL10113 Lv.12 加多利, PL20215 Lv.66 雷咚咚 on 12-15 06:02/06:07) is not
    touched by it, so its plate is logged and the entry goes on. A special
    kibo or an aggroed enemy still stops the entry. The follower throw in
    wind_chime.safe_sprite_action refuses on a close ring.
    """
    if ui.field_special_kibo() is not None:
        logger.warning('T06: special kibo in the protection radius, leaving')
        return True
    if enemy_bars(ui.device.image):
        logger.warning('T06: enemy bar at the sign, leaving')
        return True
    if ui.field_kibo_plates() or _close_plate(ui.device.image):
        logger.info('T06: passive wild kibo plate near the sign, interaction only')
    return False


def _quiet(ui):
    from tasks.explore.minigames.wind_chime import _active

    return (getattr(ui.device.image, 'shape', None) == (720, 1280, 3) and ui.is_in_main()
            and not ui.appear(POPUP_CONFIRM) and not ui.appear(MG_STRONGHOLD_TREASURE)
            and not _active(ui) and not ui.is_field_combat() and not ui.is_combo() and not ui.is_auto_fighting()
            and not ui.is_mounted() and not ui.is_flying() and not ui.is_field_locked_on()
            and ui.is_hp_bar() and .45 < ui.hp_ratio() <= 1.)


def _fresh(image, previous):
    sample = image[120:540:8, 240:1060:8]
    if previous is not None and np.count_nonzero(cv2.absdiff(sample, previous).max(axis=2) > 20) < 8:
        return None
    return sample.copy()


def _lower_tent(spec):
    """10194 is on the floating shelf 131 m above 10113 and 6.78 m to its west."""
    neighbour = minigame_spec(10194)
    if (spec != minigame_spec(10113) or spec.is_three_star or not neighbour or not neighbour.is_three_star
            or neighbour.plane != spec.plane or neighbour.pos[2] - spec.pos[2] < 120.):
        return None
    nearby = [(ident, spawner, (x, z, y)) for x, z, y, ident, spawner, *_ in load_objects(spec.plane).rows('challenge')
              if math.dist((x, z), spec.pos[:2]) < 22.]
    if len(nearby) != 2 or not all(
            any(ident == site.wm_id and spawner == 6040000 and math.dist(pos, site.pos) < .15
                for ident, spawner, pos in nearby) for site in (spec, neighbour)):
        return None
    return neighbour


def _unique_tick(image, fix, spec, neighbour):
    """Match both the tent and its tick, then rule out another possible centre on the upper site."""
    if completed_marker(image, fix, spec) is not True:
        return False
    mp = load_map(spec.plane)
    u, v = mp.world_to_image(*fix.position)

    def centre(point):
        x, y = mp.world_to_image(*point[:2])
        return (round(MINIMAP_CENTER[0] + MINIMAP_CENTER_OFFSET[0] + x - u),
                round(MINIMAP_CENTER[1] + MINIMAP_CENTER_OFFSET[1] + y - v))

    x, y = centre(spec.pos)
    nx, ny = centre(neighbour.pos)
    if not 9 <= x - nx <= 11 or abs(y - ny) > 1:
        return False
    # A shifted or partially merged tent must not attribute an upper-shelf tick
    # to the lower trail. Search the entire strip between the two predictions.
    crop = image[y-13:y+14, nx-11:x+12]
    if crop.shape != (27, x - nx + 23, 3):
        return False
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    for asset in (MG_MARKER_COMPLETE, MG_MARKER_PENDING):
        for tile in get_button(asset).templates:
            scores = cv2.matchTemplate(gray, tile.image_luma, cv2.TM_CCOEFF_NORMED)
            for row, col in zip(*np.where(scores >= .79)):
                if asset == MG_MARKER_PENDING or abs(col + nx - 3 - x) > 2 or abs(row - 3) > 2:
                    return False
    return True


def checked_by_node(ui, stop):
    """Inspect only an existing lower-bank position, without routing or casting a follower."""
    target = stop.target
    spec = minigame_spec(10113)
    if (game_lang() != 'cn' or target != spec.to_route_target() or stop.position != spec.pos[:2]
            or not ui._has_nav_context() or ui.minimap.plane != spec.plane or ui.minimap.position is None):
        return False
    node = Teleport.find(1000002)
    if (node.arrival_plane.id != spec.plane or math.dist(node.landing, (293.54, -338.08)) > .1
            or math.dist(ui.minimap.position, node.landing) > 2.5
            or ui.nav_gate_at(spec.plane, spec.pos[:2]) or ui.nav_gate_at(spec.plane, node.landing)):
        return False
    neighbour = _lower_tent(spec)
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if neighbour is None or mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return False
    first = sample = None
    for _ in ui.loop(skip_first=False, timeout=Timer(4., count=2)):
        if not _quiet(ui):
            return False
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or not all(map(math.isfinite, p))
                or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(p, node.landing) > 2.5
                or ui.nav_gate_at(spec.plane, p) or entry_risk(ui) or chest_indicators(ui)):
            return False
        floor = _floor(mesh, p)
        tracked = ui.nav_height_here(p)
        if (floor is None or not abs(floor - spec.pos[2]) <= 1.25
                or (tracked is not None and not abs(tracked - floor) <= 1.25)
                or not _unique_tick(image, fix, spec, neighbour)):
            return False
        view = _fresh(image, sample)
        if view is None:
            continue
        if first is not None:
            return math.dist(first, p) <= .35
        first, sample = p, view
    return False


def _upper_site(ui, spec, walk, start, p):
    # A fix at the PL10191 sign could be at 103.58 m or 246.18 m.
    # Only use a measured high landing and a continuous, dry upper path.
    tracked = ui.nav_height_here(p)
    if (tracked is None or not abs(tracked - start[2]) <= 1. or ui.nav_gate_at(spec.plane, p)
            or not ui.nav_flight_clear_of_gates(spec.plane, p, start[:2])):
        return False
    line = walk.line(p, start[:2])
    if line.water or line.steep or line.is_blocked:
        return False
    mesh = walk.mesh
    for q in (p, *_samples(p, start[:2], .25)):
        surface = [t for t in mesh.candidates(q) if mesh.contains(t, q)
                   and abs(mesh.height(t, q) - tracked) <= .75]
        if not surface or any(mesh.tags[t] == WATER_TAG for t in surface):
            return False
    path = mesh.route(p, start[:2], heights=(tracked, start[2]), radius=.1)
    return path.status == 'mesh' and path.points == [start[:2]] and not hasattr(path.points[0], 'kind')


def _tent_scores(gray, centre):
    """Best COMPLETE / PENDING scores within two pixels of a predicted radar tent."""
    x, y = centre
    crop = gray[y - 12:y + 13, x - 10:x + 11]
    if crop.shape != (25, 21):
        return None
    return tuple(max(cv2.minMaxLoc(cv2.matchTemplate(crop, t.image_luma, cv2.TM_CCOEFF_NORMED))[1]
                     for t in get_button(asset).templates)
                 for asset in (MG_MARKER_COMPLETE, MG_MARKER_PENDING))


def tick_beside_neighbour(image, fix):
    """PL10113's radar tent overlaps 10194's, 6.78 m west: compare both tents against each other.

    12-16 15:40, 18 m from the sign: 10113 COMPLETE .749 / PENDING .518, 10194 COMPLETE .522 / PENDING .681.
    The overlap keeps both under marker.completed_marker's .79, so it read None.

    Returns:
        bool | None: True if 10113 shows the tick and 10194 does not, False if 10113 is clearly pending.
    """
    spec = minigame_spec(10113)
    neighbour = _lower_tent(spec)
    if (neighbour is None or getattr(image, 'shape', None) != (720, 1280, 3) or fix is None or not fix.local
            or fix.plane != spec.plane or fix.position is None or not (fix.similarity >= .68 and fix.inlier >= .42)
            or not 11.5 <= math.dist(fix.position, spec.pos[:2]) <= 35.):
        return None
    mp = load_map(spec.plane)
    u, v = mp.world_to_image(*fix.position)

    def centre(point):
        x, y = mp.world_to_image(*point[:2])
        return (round(MINIMAP_CENTER[0] + MINIMAP_CENTER_OFFSET[0] + x - u),
                round(MINIMAP_CENTER[1] + MINIMAP_CENTER_OFFSET[1] + y - v))

    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    own, other = _tent_scores(gray, centre(spec.pos)) or (None,), _tent_scores(gray, centre(neighbour.pos))
    if own[0] is None or other is None:
        return None
    (done, pending), (other_done, other_pending) = own, other
    if max(done, pending) < .65 or max(other_done, other_pending) < .6:
        return None
    if done - pending >= .15 and other_pending - other_done >= .08:
        return True
    if pending - done >= .15:
        return False
    return None


def read_lower_tick(ui):
    """Two fresh local fixes with the same answer, from where she stands.

    12-16 19:51: read right after the teleport landing, it gave nothing in 3 s (no frame kept); allow 6 s and
    keep the last frame of a failed read.
    """
    previous = None
    seen = None
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=8)):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_field_combat()):
            previous = None
            continue
        fix = ui.minimap.update(image, rotation=False)
        value = tick_beside_neighbour(image, fix)
        seen = fix
        if value is None:
            previous = None
            continue
        if previous is not None and previous[0] is value and math.dist(previous[1], fix.position) <= .45:
            return value
        previous = value, fix.position
    logger.info(f'T06 pl=10113: no two-tent read, last fix {getattr(seen, "position", None)} '
                f'local={getattr(seen, "local", None)} sim={getattr(seen, "similarity", None)}')
    if hasattr(ui, '_mg_diag'):
        ui._mg_diag(minigame_spec(10113), 'two_tents')
    return None
