"""Verify the investigation at PL10202's first pillar before looking for its guards."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIELD_ENGAGE
from tasks.explore.minigames import altar
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.objects import load_objects
from tasks.map.world.world import DONE, FAILED, SKIP

STANCE = (250.97, 239.37)


def _isolated_pillar(child, pillar):
    """The measured 1 m marker belongs to the single challenge object. Reject competing prompts."""
    nearby = []
    for kind, objects in load_objects(child.plane).objects.items():
        for x, z, y, _, spawner, *_ in objects:
            if math.dist((x, z), STANCE) <= 8. and abs(y - pillar[2]) <= 4.:
                nearby.append((kind, spawner, (x, z, y)))
    return (len(nearby) == 1 and nearby[0][:2] == ('challenge', 6040000)
            and math.dist(nearby[0][2], pillar) <= .1)


def _read(ui, child, pillar, goals):
    """Return a live local fix and the parent objective. Never accept a different child's progress."""
    image = ui.device.image
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or not altar._active(ui) or ui.is_flying() or ui.is_mounted()
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
        return FAILED
    fix = ui.minimap.update(image, rotation=True)
    here = fix.position
    if (here is None or not fix.local or fix.plane != child.plane or not (fix.similarity >= .68 and fix.inlier >= .42)
            or math.dist(here, pillar[:2]) > 12. or ui.nav_gate_at(child.plane, here)):
        return FAILED
    if _protected(ui) or _close_plate(image):
        return SKIP
    mesh = getattr(ui.nav_walk(child.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return FAILED
    height, tracked = _floor(mesh, here), ui.nav_height_here(here)
    if (height is None or abs(height - pillar[2]) > 2. or (tracked is not None and abs(tracked - height) > 1.25)
            or not ui.nav_flight_clear_of_gates(child.plane, here, pillar[:2])):
        return FAILED
    rows = altar.OCR_ALTAR_ROWS_CN.detect_and_ocr(image)
    objectives = list(altar._goal_rows(rows, goals_known=True))
    state = altar.repair_progress(rows, goals)
    if (len(objectives) != 3 or {title for title, _, total, _ in objectives if total == 1} != set(goals)
            or state not in ((0, frozenset()), (1, frozenset({0})))):
        return FAILED
    return fix, state[0]


def _action(ui, fix, pillar):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    # 22:14:05–10: at (250.97,239.37) the hero faced 126°, the
    # camera 80°. The only other text in the strip was the 1m pin.
    if (math.dist(fix.position, STANCE) > .6 or not 1. <= math.dist(fix.position, pillar[:2]) <= 2.
            or fix.rotation is None or abs(angle_diff(bearing(fix.position, pillar), fix.rotation)) > 22.
            or fix.camera is None or abs(angle_diff(fix.camera, 80.)) > 12.):
        return None
    rows = OCR_MG_INTERACT.detect_and_ocr(ui.device.image)
    if len(rows) != 2:
        return None
    action, pin = sorted(rows, key=lambda row: row.center[1])
    if (action.ocr_text.strip() != '调查' or math.dist(action.center, (809, 364)) > 8.
            or pin.ocr_text.strip() != '1m' or math.dist(pin.center, (767, 491)) > 6.):
        return None
    return action


def guard_child(ui, child, before, goals):
    """Investigate once, then require live guard evidence or the actual repair before returning to the parent."""
    parent = minigame_spec(10202)
    if (game_lang() != 'cn' or before != 0 or child.id != 10213 or child.plane != 100000 or not parent
            or child != child_playable_spec(parent, 10213) or goals != altar.repair_goals(parent)
            or not ui._has_nav_context()):
        return FAILED
    pillars = child.objects_by_spawner(30100)
    if len(pillars) != 1 or len(child.objects_by_spawner(99010)) != 2:
        return FAILED
    pillar = child.object_world_pos(pillars[0])
    if not _isolated_pillar(child, pillar):
        return FAILED
    previous = None
    tapped = fought = False
    deadline = time.monotonic() + 90.
    quiet_until = time.monotonic() + 12.
    for _ in ui.loop(skip_first=False, timeout=Timer(90., count=2)):
        if time.monotonic() >= min(quiet_until, deadline):
            return FAILED
        read = _read(ui, child, pillar, goals)
        if isinstance(read, str):
            return read
        fix, cleared = read
        image = ui.device.image
        bars = enemy_bars(image)
        engaged = ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
        if not tapped and (cleared or engaged or bars):
            return FAILED
        if cleared:
            if engaged or bars:
                return FAILED
            signal = 'cleared'
        elif engaged or bars:
            if not (engaged and bars):
                previous = None
                continue
            signal = 'guards'
        elif tapped:
            # Only a precise repair row can send a quiet fight back to
            # the parent's ordinary double-read repair routine.
            from tasks.explore.minigames.runner import OCR_MG_INTERACT

            if not fought:
                previous = None
                continue
            rows = OCR_MG_INTERACT.detect_and_ocr(image)
            if (math.dist(fix.position, pillar[:2]) > 2.8 or len(rows) != 1
                    or rows[0].ocr_text.strip() != '修复' or math.dist(rows[0].center, (809, 364)) > 10.):
                previous = None
                continue
            signal = 'repair'
        else:
            row = _action(ui, fix, pillar)
            if row is None:
                previous = None
                continue
            signal = 'investigate'
        view = image[120:540:8, 240:1060:8]
        if (previous is None or previous[0] != signal or math.dist(previous[1], fix.position) > .35
                or (signal == 'investigate' and math.dist(previous[3], row.center) > 6.)):
            previous = signal, fix.position, view.copy(), row.center if signal == 'investigate' else None
            continue
        if np.count_nonzero(cv2.absdiff(view, previous[2]).max(axis=2) > 20) < 8:
            continue
        if time.monotonic() >= min(quiet_until, deadline):
            return FAILED
        previous = None
        if signal in ('repair', 'cleared'):
            return DONE
        if signal == 'investigate':
            logger.info(f'T14 pl=10202: investigate first guard pillar once at {fix.position}')
            ui.device.click(row.button)
            tapped = True
        else:
            # FieldCombat starts a search walk at FIELD_ENGAGE. Return
            # to the parent objective and check the guards before then.
            remaining = deadline - time.monotonic()
            if remaining < 1:
                return FAILED
            result = ui.field_fight(provoke=False, timeout=min(FIELD_ENGAGE - 1., remaining),
                                    shiny_action='abort')
            fought = True
            if result in ('shiny', 'shiny_starlink', 'avoid'):
                return SKIP
            if result not in ('win', 'none', 'timeout'):
                return FAILED
        quiet_until = time.monotonic() + 12.
    return FAILED
