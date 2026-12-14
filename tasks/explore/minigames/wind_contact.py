"""Recheck the lower wind-chime tent and the upper ledge's investigation prompt in place."""
import math
import time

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
from tasks.map.resource.resource import angle_diff, bearing, load_map
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.objects import load_objects
from tasks.map.world.world import FAILED, SKIP


def entry_risk(ui):
    """Whether tapping the 调查 row of a wind sign is unsafe now.

    The tap only interacts with the sign. A passive wild kibo near the sign
    (PL10113 Lv.12 加多利, PL20215 Lv.66 雷咚咚 on 12-15 06:02/06:07) is not
    touched by it, so its plate is logged and the entry goes on. A special
    kibo or an aggroed enemy still stops the entry. The follower throw in
    wind_chime.safe_sprite_action keeps the full plate guard.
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


def face_ledge_sprite(ui, spec, start):
    """PL10191: turn in place on the upper shelf and reread the existing investigation row."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT
    from tasks.explore.minigames.wind_chime import _sprite_badge, flowers

    if (game_lang() != 'cn' or spec != minigame_spec(10191) or not ui._has_nav_context()
            or start != spec.object_world_pos(spec.objects_by_spawner(6021220)[0])):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return SKIP
    deadline = time.monotonic() + 10.
    previous = anchor = prior_error = prompt = None
    turns = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(10., count=3)):
        if not _quiet(ui) or time.monotonic() > deadline:
            return SKIP
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or not all(map(math.isfinite, p))
                or fix.camera is None or not math.isfinite(fix.camera)
                or not (fix.similarity >= .68 and fix.inlier >= .42)
                or entry_risk(ui) or chest_indicators(ui)):
            return SKIP
        if not .85 <= math.dist(p, start[:2]) <= 2.45:
            return None if not turns else FAILED
        if anchor is None:
            anchor = p
        if math.dist(anchor, p) > .3 or not _upper_site(ui, spec, walk, start, p):
            return SKIP
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image)
                if 750 <= r.center[0] <= 940 and 295 <= r.center[1] <= 432]
        if rows:
            if (len(rows) != 1 or (rows[0].ocr_text or '').strip() != '调查' or rows[0].score < .90
                    or math.dist(rows[0].center, (809, 364)) > 12. or not _sprite_badge(image)):
                return SKIP
            view = _fresh(image, prompt[1] if prompt else None)
            if view is None:
                continue
            if prompt and math.dist(rows[0].center, prompt[0]) <= 6.:
                if not _quiet(ui) or entry_risk(ui) or time.monotonic() > deadline:
                    return SKIP
                from tasks.explore.minigames.wind_melody import prepare

                melody = prepare(ui, spec, start, p, flowers(spec))
                if melody is None:
                    return FAILED
                ui._wind_melody = melody
                return True
            prompt = rows[0].center, view
            previous = None
            continue
        if prompt:
            return FAILED
        error = angle_diff(bearing(p, start), fix.camera)
        if abs(error) <= 24.:
            if not turns:
                return None
            continue
        if turns >= 2 or (prior_error is not None and abs(error) > prior_error - 8.):
            continue
        view = _fresh(image, previous[1] if previous else None)
        if view is None:
            continue
        if previous and abs(angle_diff(previous[0], fix.camera)) <= 6.:
            if not _quiet(ui) or entry_risk(ui) or time.monotonic() > deadline:
                return SKIP
            ui.joystick.camera_turn(max(-82., min(82., .68 * error)))
            turns += 1
            previous, prior_error = None, abs(error)
        else:
            previous = fix.camera, view
    return FAILED
