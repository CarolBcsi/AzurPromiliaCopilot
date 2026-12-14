"""Recheck the single unscored pointing-grass tent in the PL20261 clearing."""
import math
import re

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_RESTART
from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.chest.indicator import chest_indicators
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _clear_pad, _floor
from tasks.explore.minigames.camps import _close_plate, _dry_camp_step, _protected
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.marker import MarkerConfirmation
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX, RADAR_SPECS
from tasks.map.resource.resource import load_map
from tasks.map.route.objects import load_objects
from tasks.map.world.world import DONE, FAILED, SKIP

# 20m southwest puts this tent 24px from the arrow. The second waypoint
# of the actual trail is out over a cliff east of the grass.
LOOKOUT = (527.54, 154.34)


def _isolated(spec, grass):
    if any(other.id != spec.id and math.dist(other.pos[:2], spec.pos[:2]) < 22.
           for other in minigame_specs(spec.plane)):
        return False
    anchored = False
    for kind, rows in load_objects(spec.plane).objects.items():
        for x, z, _, ident, spawner, *_ in rows:
            if ident == spec.wm_id:
                # The world marker and playable data place this tent .06m apart.
                if kind != 'challenge' or spawner != 6040000 or math.dist((x, z), spec.pos[:2]) > .3:
                    return False
                anchored = True
                continue
            gap = min(math.dist((x, z), grass[:2]), math.dist((x, z), LOOKOUT))
            if gap < 8. or (kind in ('enemy_fixed', 'enemy_random', 'boss', 'kibo') and gap < 22.):
                return False
    return anchored


def _safe(ui):
    return (getattr(ui.device.image, 'shape', ()) == (720, 1280, 3) and ui.is_in_main()
            and not ui.appear(POPUP_CONFIRM) and not ui._mg_is_challenge_hud()
            and not ui.appear(MG_SUBMAP_RESTART, similarity=.78)
            and not ui.is_mounted() and not ui.is_flying() and not ui.is_field_combat()
            and not ui.is_auto_fighting() and not ui.is_combo() and not enemy_bars(ui.device.image)
            and not _protected(ui) and not _close_plate(ui.device.image) and not chest_indicators(ui))


def _fix(ui, spec, mesh, point, reach):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    here = fix.position
    if (fix.plane != spec.plane or not fix.local or here is None or not all(map(math.isfinite, here))
            or not (fix.similarity >= .68 and fix.inlier >= .42) or math.dist(here, point[:2]) > reach
            or ui.nav_gate_at(spec.plane, here)):
        return None
    floor = _floor(mesh, here)
    tracked = ui.nav_height_here(here)
    if (floor is None or abs(floor - point[2]) > .75
            or (tracked is not None and abs(tracked - floor) > 1.5)):
        return None
    return fix


def _rows(image):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    return [row for row in OCR_MG_INTERACT.detect_and_ocr(image)
            if 740 <= row.center[0] <= 980 and 260 <= row.center[1] <= 465]


def _lookout_pin(image, rows):
    """Only at the lookout: a tracked destination high above the interaction strip."""
    if len(rows) != 1:
        return None
    row = rows[0]
    if (not re.fullmatch(r'[1-9][0-9]{2}m', row.ocr_text or '')
            or not math.dist(row.center, (955, 269)) <= 6.
            or not getattr(row, 'score', 0.) >= .95 or not hasattr(row, 'box')):
        return None
    a, b, c, d = row.box
    if not (39 <= c - a <= 51 and 18 <= d - b <= 27 and d < 288):
        return None
    # 12:17:57: 927m at (955,269), gold star at (954,235). The wheat
    # behind it shifted the mean colour. Require both the shape and the white core.
    x, y = row.center
    search = (x - 20, y - 54, x + 20, y - 14)
    template = get_button(MG_NEST_DISTANCE_STAR).templates[0]
    star = template.match_template(image, search=search, similarity=.85)
    if not star or math.dist(star.area.center(), (x, y - 34)) > 2.5:
        return None
    if not template.match_template_white(image, search=star.area, threshold=195, similarity=.72):
        return None
    return row.ocr_text


def _check_tent(ui, spec, walk, here):
    floor = _floor(walk.mesh, here)
    height = _floor(walk.mesh, LOOKOUT)
    scale = load_map(spec.plane).px_per_m
    radius = math.dist(spec.pos[:2], LOOKOUT)
    if (height is None or floor is None or ui.nav_gate_at(spec.plane, LOOKOUT)
            or (radius - 2.) * scale < MIN_RADAR_RADIUS_PX or (radius + 2.) * scale > RADAR_SPECS['minigame'][2]
            or not _clear_pad(walk, LOOKOUT, height)):
        return FAILED
    pad = (*LOOKOUT, height)
    if not _dry_camp_step(ui, spec, walk, (here, floor), pad):
        return FAILED
    if not ui._mg_move_to(spec.plane, pad, threshold=1.35, speed='walk', allow_fly=False, timeout=22.):
        return FAILED
    marker = MarkerConfirmation(spec)
    last_view = None
    last_pin = None
    for _ in ui.loop(skip_first=False, timeout=Timer(7., count=3)):
        if not _safe(ui):
            return SKIP
        image = ui.device.image
        fix = _fix(ui, spec, walk.mesh, pad, 2.)
        if fix is None:
            return FAILED
        rows = _rows(image)
        pin = _lookout_pin(image, rows)
        if rows and pin is None:
            return FAILED
        if last_view is not None and last_pin != pin:
            return FAILED
        view = image[120:540:8, 240:1060:8]
        if last_view is not None:
            # The last 12:17:57 JPEG and WebP were the same frame.
            if pin and np.count_nonzero(cv2.absdiff(view, last_view).max(axis=2) > 20) < 8:
                continue
            if np.array_equal(view, last_view):
                continue
        last_view, last_pin = view.copy(), pin
        checked = marker.observe(image, fix)
        if checked is True:
            logger.info(f'T11 pl={spec.id}: verified prior completion tick from {fix.position}')
            ui._mg_checked_grass = spec.id
            return DONE
        if checked is False:
            break
    return FAILED


def investigate_or_verify(ui, spec):
    """True starts the ordinary trail. Only a separate checked-tent observation returns DONE."""
    if (spec.id != 20261 or spec.type != 11 or spec.plane != 101000 or spec.is_three_star
            or game_lang() != 'cn' or spec != minigame_spec(20261) or not ui._has_nav_context()):
        return SKIP
    starters = spec.objects_by_spawner(6021150)
    if len(starters) != 1 or ui.nav_gate_at(spec.plane, spec.pos[:2]):
        return SKIP
    grass = spec.object_world_pos(starters[0])
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.vertex_y is None or mesh.tags is None or not _isolated(spec, grass)
            or ui.nav_gate_at(spec.plane, grass[:2])):
        return SKIP
    previous = last_view = None
    seen = False
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=4)):
        if not _safe(ui):
            return SKIP
        image = ui.device.image
        fix = _fix(ui, spec, mesh, grass, 1.5)
        if fix is None:
            return FAILED
        view = image[120:540:8, 240:1060:8].tobytes()
        if view == last_view:
            continue
        last_view = view
        rows = _rows(image)
        stable = previous and math.dist(previous[0], fix.position) <= .25
        if rows:
            # The verified 12/10 entry was 调查 at (805,364).
            if (len(rows) != 1 or ''.join((rows[0].ocr_text or '').split()) != '调查'
                    or math.dist(rows[0].center, (805, 364)) > 18.):
                return SKIP
            seen = True
            if stable and previous[1] and math.dist(previous[1], rows[0].center) <= 6.:
                ui.device.click(rows[0].button)
                return True
            previous = fix.position, rows[0].center
        elif stable and not seen:
            return _check_tent(ui, spec, walk, fix.position)
        else:
            previous = fix.position, None
    return FAILED
