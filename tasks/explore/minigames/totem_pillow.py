"""Inspect the CN pillow challenge at PL20100. Only the build row can open the preview."""
import math
import time
from copy import copy

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_CHECKED, MG_DRAWER_GOLD, MG_DRAWER_SILVER, MG_DRAWER_START, MG_TOTEM_TITLE
from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from assets.explore.pillow.asset import MG_PILLOW_GOLD, MG_PILLOW_MARKER, MG_PILLOW_TITLE
from assets.explore.totem.asset import MG_TOTEM_CHECK, MG_TOTEM_PAUSED, MG_TOTEM_PLACE
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.totem_entry import _pedestal_floor
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff, bearing

_BASE = (-97.23, 621.676, 236.133)
_WEST = (-98.51, 622.22)
_NORTH = (-97.72, 622.84)
_EAST = (-95.19, 621.47)
_NORTHEAST = (-96.81, 622.93)
_OUTER = (-96.04, 622.98)
_SOUTHWEST = (-98.35, 621.34)


def _east_cone(tracker, fix, image, expected=355.):
    """The tent overlaps the outer minimap cone. Check two inner annuli on this same fix."""
    if not isinstance(tracker, MinimapTracker) or tracker.result is not fix or tracker.map is None:
        return None
    crop = np.ascontiguousarray(tracker.get_minimap(image))
    match = tracker._locate(crop, tracker.get_mask(crop), fix.position, 0.)
    if (not match or match.border or not (match.similarity >= .95 and match.inlier >= .5)
            or math.dist(match.position, fix.position) > .12):
        return None
    local = copy(tracker)
    local.CONE_CONTRAST = 10.
    angles = []
    for radius in ((14, 30), (17, 41)):
        local.CONE_RADIUS = radius
        screen = local.update_camera(match)
        if screen is None:
            return None
        angle = local.map.screen_to_bearing(screen)
        if not abs(angle_diff(angle, expected)) <= 4.:
            return None
        angles.append(angle)
    if abs(angle_diff(*angles)) > 3.:
        return None
    return sum(angles) / 2


def _layout(spec, base):
    if (game_lang() != 'cn' or spec.id != 20100 or spec.plane != 101000 or spec.type != 16
            or spec != minigame_spec(20100) or spec.scores != (2, 7, 11) or base != _BASE):
        return False
    bases = spec.objects_by_tag('base')
    params = spec.parsed_params()
    return (len(bases) == 1 and bases[0].spawner == 6044000 and spec.object_world_pos(bases[0]) == base
            and params.get('IsActiveJenga') == '1' and params.get('TargetMaxCount') == '14'
            and params.get('JengaArchiveName') == 'TestDieDieLe_8')


def _pillow_view(ui, spec, image, *, turned=False):
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui._mg_is_challenge_hud()
            or any(ui.appear(a) for a in (POPUP_CONFIRM, GET_REWARD, MG_DRAWER_START, MG_TOTEM_TITLE,
                                           MG_TOTEM_CHECK, MG_TOTEM_PLACE, MG_TOTEM_PAUSED))
            or ui.is_mounted() or ui.is_flying() or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
            or ui.is_field_locked_on(image) or ui.joystick.is_down or _saddle_colour(image) != 'white'
            or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1. or enemy_bars(image)
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
        return None
    fix = ui.minimap.update(image, rotation=True)
    p = fix.position
    if (not fix.local or fix.plane != spec.plane or p is None or fix.rotation is None
            or not all(map(math.isfinite, (*p, fix.rotation)))
            or not (fix.similarity >= .86 and fix.inlier >= .5)
            or ui.nav_gate_at(spec.plane, p) or ui.nav_gate_at(spec.plane, _BASE[:2])
            or not _pedestal_floor(ui, spec, p, _BASE) or _protected(ui, labelled=True) or _close_plate(image)):
        return None
    gap = math.dist(p, _BASE[:2])
    error = abs(angle_diff(bearing(p, _BASE), fix.rotation))
    # North edge of the platform. At 02:57:59 the player had stopped
    # facing east. Both inner rings gave 344° and the base lay to the
    # south. A short change of facing is enough to recheck the prompt.
    if (fix.camera is not None and abs(angle_diff(fix.camera, 344.)) <= 4.
            and -.56 <= p[0]-_BASE[0] <= -.08 and 1.08 <= p[1]-_BASE[1] <= 1.45
            and 1.12 <= gap <= 1.55 and 55. <= error <= 85. and not turned
            and abs(angle_diff(fix.rotation, 96.)) <= 6. and fix.similarity >= .95 and fix.inlier >= .5):
        heading = _east_cone(ui.minimap, fix, image, expected=344.)
        if heading is None or abs(angle_diff(heading, fix.camera)) > 3.:
            return None
        result = copy(fix)
        result.camera = heading
        return result
    # 23:45:48. The minimap tent obscured the outer cone while the
    # player faced away on the north-east edge of the platform.
    if (p[0] > _BASE[0]+.48 and p[1] > _BASE[1]+.5 and fix.camera is not None
            and abs(angle_diff(fix.camera, 346.)) <= 5.
            and math.dist(p, _OUTER) <= (.95 if turned else .24)):
        if turned:
            if not .78 <= gap <= 1.77 or error > 23.:
                return None
        elif not (1.55 <= gap <= 1.96 and 123. <= error <= 151. and abs(angle_diff(fix.rotation, 85.)) <= 6.):
            return None
        angle = _east_cone(ui.minimap, fix, image, expected=346.)
        if angle is None or abs(angle_diff(angle, fix.camera)) > 4.:
            return None
        result = copy(fix)
        result.camera = angle
        return result
    # 21:31:56. A gap in the outer ring hid the camera on two
    # views. Both inner rings still measured 335–337 degrees.
    if (turned and -.55 <= p[0]-_BASE[0] <= 0. and .6 <= p[1]-_BASE[1] <= 1.29
            and .7 <= gap <= 1.3 and error <= 22. and fix.camera is not None
            and abs(angle_diff(fix.camera, 344.)) <= 4. and fix.similarity >= .95 and fix.inlier >= .5):
        return fix if _east_cone(ui.minimap, fix, image, expected=344.) is not None else None
    near = math.dist(p, _NORTHEAST)
    if near <= (.74 if turned else .2) and (not turned or p[1] > _BASE[1] + .55):
        if (fix.camera is not None and not abs(angle_diff(fix.camera, 336.)) <= 5.
                or not (.60 <= gap <= 1.47 and error <= 25. if turned else
                        1.16 <= gap <= 1.53 and 90. <= error <= 116. and abs(angle_diff(fix.rotation, 95.)) <= 6.)):
            return None
        angle = _east_cone(ui.minimap, fix, image, expected=336.)
        if angle is None:
            return None
        result = copy(fix)
        result.camera = angle
        return result
    if fix.camera is None or not math.isfinite(fix.camera):
        return None
    # 16:50:01. From the north, both views were empty at 1.27 m,
    # facing 101° instead of 157°. Never cross the base while turning.
    if turned:
        if (.68 <= gap <= 1.8 and math.dist(p, _EAST) <= 1.4 and p[0] > _BASE[0] + .6
                and abs(p[1] - _EAST[1]) <= .55 and error <= 25.):
            return fix
        return fix if .6 <= gap <= 1.45 and math.dist(p, _NORTH) <= .72 and error <= 35. else None
    # 18:41:18: the player stopped just over two metres east of
    # the pedestal with their back to it. The outer cone alternated
    # between 34° and 355° without any movement or camera input.
    if (math.dist(p, _EAST) <= .2 and 1.85 <= gap <= 2.25 and 142 <= error <= 167
            and abs(angle_diff(fix.rotation, 121.)) <= 5.
            and min(abs(angle_diff(fix.camera, a)) for a in (355., 34.)) <= 6.):
        angle = _east_cone(ui.minimap, fix, image)
        if angle is None:
            return None
        result = copy(fix)
        result.camera = angle
        return result
    if (math.dist(p, _NORTH) <= .2 and 1.1 <= gap <= 1.45 and 48 <= error <= 66
            and abs(angle_diff(fix.camera, 30.)) <= 6. and abs(angle_diff(fix.rotation, 101.)) <= 6.):
        return fix
    if error > 40.:
        return None
    # 01:37:10 the arrival fix shifted .42m as the walk finished.
    # The unmounted player still had the single build row in reach.
    if (math.dist(p, (-97.88, 622.25)) <= .16 and .78 <= gap <= 1.02 and error <= 23.
            and abs(angle_diff(fix.camera, 344.)) <= 4. and abs(angle_diff(fix.rotation, 114.)) <= 5.
            and fix.similarity >= .95 and fix.inlier >= .54):
        return fix
    if (math.dist(p, _SOUTHWEST) <= .21 and 1. <= gap <= 1.4 and error <= 18.
            and abs(angle_diff(fix.camera, 263.)) <= 5. and abs(angle_diff(fix.rotation, 85.)) <= 5.
            and fix.similarity >= .95 and fix.inlier >= .5):
        return fix
    if math.dist(p, _WEST) <= .65 and 1. <= gap <= 1.8:
        return fix
    # 15:19:09. The last walking step coasted 0.7 m into the
    # northeast stance. Wait for the position to settle before tapping.
    if (.72 <= gap <= 1.4 and abs(angle_diff(fix.camera, 64.)) <= 9.
            and abs(angle_diff(fix.rotation, 223.)) <= 12.
            and min(math.dist(p, q) for q in ((-96.12, 622.24), (-96.76, 622.36))) <= .28):
        return fix
    return None


def inspect_pillow(ui, spec):
    """Verify the distinct pillow preview, including its gold condition and the original start button."""
    if not _layout(spec, _BASE):
        return None
    before = None
    for _ in ui.loop(skip_first=False, timeout=7.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.appear(MG_TOTEM_PAUSED):
            return None
        if (ui.is_in_main() or not all(ui.appear(a) for a in (
                MG_PILLOW_TITLE, MG_PILLOW_GOLD, MG_DRAWER_GOLD, MG_DRAWER_SILVER, MG_DRAWER_START))):
            before = None
            continue
        rows = ui.match_multi(MG_DRAWER_CHECKED, search=(820, 278, 866, 411))
        checked = []
        for row in rows:
            x, y = row.area[:2]
            i = round((y-308)/32)
            if i not in (0, 1, 2) or i in checked or abs(x-835) > 4 or abs(y-308-32*i) > 4:
                return None
            checked.append(i)
        current = tuple(sorted(checked))
        image = ui.device.image
        sample = image[100:563:6, 90:680:6]
        if before and before[0] == current and np.count_nonzero(cv2.absdiff(sample, before[1]).max(axis=2) > 23) >= 24:
            return current
        before = current, sample.copy()
    return None


def _southwest_pin(image, fix, row):
    """At the west edge of the base the 939 m tracked quest sits just below the attack button."""
    if (math.dist(fix.position, _SOUTHWEST) > .21 or abs(angle_diff(fix.camera, 263.)) > 5.
            or row.ocr_text.strip() != '939m' or row.score < .97 or math.dist(row.center, (913, 534)) > 4.):
        return False
    x1, y1, x2, y2 = row.box
    if not (43 <= x2-x1 <= 54 and 17 <= y2-y1 <= 24):
        return False
    x, y = row.center
    icon = get_button(MG_NEST_DISTANCE_STAR).templates[0]
    star = icon.match_template(image, search=(x-21, y-52, x+21, y-10), similarity=.81)
    if not star or math.dist(star.area.center(), (x, y-31)) > 2.:
        return False
    return bool(icon.match_template_white(image, search=star.area, threshold=195, similarity=.72))


def _distance_badge(image, fix, rows):
    """The small white tent above 1m was read as an extra character at the edge of the column."""
    if (len(rows) not in (2, 3) or math.dist(fix.position, _WEST) > .65
            or not .9 <= math.dist(fix.position, _BASE[:2]) <= 1.65):
        return False
    label = rows[-1]
    if (label.ocr_text.strip() != '1m' or label.score < .97 or math.dist(label.center, (965, 530)) > 4.
            or not 17 <= label.box[2]-label.box[0] <= 27 or not 16 <= label.box[3]-label.box[1] <= 26):
        return False
    marker = get_button(MG_PILLOW_MARKER).match(image)
    if not marker or math.dist(marker.area.center(), (966, 503)) > 3.:
        return False
    if len(rows) == 3:
        icon = rows[1]
        x1, y1, x2, y2 = icon.box
        if (math.dist(icon.center, marker.area.center()) > 4. or not 22 <= x2-x1 <= 32
                or not 29 <= y2-y1 <= 40 or len(icon.ocr_text.strip()) > 1):
            return False
    return True


def open_pillow(ui, spec, base):
    """Return True only after tapping 堆叠抱枕 once. No start, teardown, reset or confirmation here."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if not _layout(spec, base) or not ui._has_nav_context():
        return False
    previous = turn = None
    for _ in ui.loop(skip_first=False, timeout=Timer(9., count=4)):
        stamp = time.monotonic()
        if turn is not None and stamp - turn < .55:
            continue
        image = ui.device.image
        fix = _pillow_view(ui, spec, image, turned=turn is not None)
        if fix is None:
            return False
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if image is not ui.device.image:
            return False
        elapsed = time.monotonic() - stamp
        # 03:42:21–29: the west approach kept one exact build row
        # for eight frames. A slower observation may establish the
        # first reading only. Never turn or tap from a slow view.
        observe_only = elapsed > .65
        if observe_only and (elapsed > 1.2 or turn is not None or not rows
                             or math.dist(fix.position, _WEST) > .3 or fix.similarity < .95 or fix.inlier < .54):
            previous = None
            continue
        view = image[120:540:8, 240:1060:8]
        stable = (previous and 0. < stamp - previous[0] <= 1.6 and math.dist(previous[1], fix.position) <= .2
                  and abs(angle_diff(previous[2], fix.camera)) < 8. and abs(angle_diff(previous[3], fix.rotation)) < 10.
                  and np.count_nonzero(cv2.absdiff(view, previous[5]).max(axis=2) > 20) >= 8)
        direction = bearing(fix.position, _BASE)
        if abs(angle_diff(direction, fix.rotation)) > 40.:
            if rows or turn is not None:
                return False
            if stable and previous[4] is None:
                east = math.dist(fix.position, _EAST) <= .2
                logger.info(f'T16 pl=20100: face the base from {fix.position}, camera {fix.camera:.1f}°')
                walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, 320 if east else 110)
                previous, turn = None, time.monotonic()
            else:
                previous = stamp, fix.position, fix.camera, fix.rotation, None, view.copy()
            continue
        if not rows:
            previous = None
            continue
        if len(rows) == 2 and turn is None and _southwest_pin(image, fix, rows[1]):
            rows = rows[:1]
        if _distance_badge(image, fix, rows):
            rows = rows[:1]
        # 14:08:31. The four-character action spans (789,351)–(862,377).
        # Reject the entire column on any other action, including 推倒抱枕.
        if len(rows) != 1:
            return False
        row = rows[0]
        x1, y1, x2, y2 = row.box
        if (row.ocr_text.strip() != '堆叠抱枕' or not row.score >= .95
                or not 65 <= x2 - x1 <= 82 or not 20 <= y2 - y1 <= 31
                or math.dist(row.center, (825, 364)) > 8.):
            return False
        if (stable and previous[4] is not None and math.dist(previous[4], row.center) <= 5.
                and not observe_only and time.monotonic()-stamp <= .65 and image is ui.device.image):
            logger.info('T16 pl=20100: confirmed the pillow build row twice, inspecting the preview')
            ui.device.click(row.button)
            return True
        previous = stamp, fix.position, fix.camera, fix.rotation, row.center, view.copy()
    return False
