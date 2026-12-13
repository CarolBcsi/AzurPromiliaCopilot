"""PL20322: keep the first distant sighting stationary until close contact is confirmed."""
import math
import time

import cv2
import numpy as np

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.field import ENEMY_TOP_BAR_Y, FAR_BAR_HEIGHT, FIELD_ENGAGE
from tasks.explore.minigames import stronghold
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP


def _close(bars):
    return [b for b in bars if b.y > ENEMY_TOP_BAR_Y and (b.h > FAR_BAR_HEIGHT or b.y >= 300)]


def _on_floor(ui, spec, mesh, fix, anchor, guard):
    p = fix.position
    if (p is None or not fix.local or fix.plane != spec.plane or not (fix.similarity >= .68 and fix.inlier >= .42)
            or not math.dist(p, anchor) <= .75 or math.dist(p, spec.pos[:2]) > spec.range
            or math.dist(p, guard[:2]) > 12. or ui.nav_gate_at(spec.plane, p)
            or not ui.nav_flight_clear_of_gates(spec.plane, p, guard[:2])):
        return False
    # 05:58:41 stopped just outside the walkable triangles. A nearby
    # surface is insufficient evidence of the floor under the character.
    y = stronghold._dry_height(mesh, p)
    tracked = ui.nav_height_here(p)
    return (y is not None and abs(y - guard[2]) <= 1.5
            and (tracked is None or abs(tracked - y) <= 1.25))


def _protected(ui):
    return ui.field_special_kibo() is not None or ui.field_kibo_plates() or _close_plate(ui.device.image)


def observe_contact(ui, spec, fix, deadline):
    """Return only the unused part of this bout, or a terminal failure/skip. No input is sent."""
    start = time.monotonic()
    until = min(deadline, start + FIELD_ENGAGE - 1.)
    if (game_lang() != 'cn' or spec.id != 20322 or spec != minigame_spec(20322) or until - start < 1.
            or getattr(ui.device.image, 'shape', None) != (720, 1280, 3)):
        return FAILED
    bars = stronghold.enemy_bars(ui.device.image)
    if not bars or any(b.y <= ENEMY_TOP_BAR_Y for b in bars):
        return FAILED
    if _close(bars):
        # A first sighting already at close range keeps the original short limit.
        return until - start
    if not ui._has_nav_context() or fix.position is None:
        return FAILED
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return FAILED
    if _protected(ui):
        return SKIP
    anchor = fix.position
    guards = [spec.object_world_pos(o) for o in spec.objects_by_tag('monster')]
    near = [p for p in guards if math.dist(p[:2], anchor) <= 12.]
    if len(near) != 1 or not _on_floor(ui, spec, mesh, fix, anchor, near[0]):
        return FAILED
    previous = None
    for _ in ui.loop(skip_first=False, timeout=(FIELD_ENGAGE - 1., 2)):
        image = ui.device.image
        if (time.monotonic() >= until or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_mounted() or ui.is_flying()
                or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1.
                or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
            return FAILED
        now = ui.minimap.update(image, rotation=False)
        if _protected(ui):
            return SKIP
        if not _on_floor(ui, spec, mesh, now, anchor, near[0]):
            return FAILED
        bars = stronghold.enemy_bars(image)
        if any(b.y <= ENEMY_TOP_BAR_Y for b in bars):
            return FAILED
        close = _close(bars)
        if not close:
            previous = None
            continue
        sample = image[120:540:8, 240:1060:8]
        if previous and np.count_nonzero(cv2.absdiff(sample, previous[0]).max(axis=2) > 20) < 8:
            continue
        if stronghold.progress(ui, len(guards)) != (0, 0):
            return FAILED
        active = ui.is_field_combat() or ui.is_combo()
        # Both views must still show a nearby bar. A fading combo by
        # itself must never trigger the normal controller's pursuit.
        if (previous and (active or previous[1]) and math.dist(previous[2], now.position) <= .35
                and any(math.dist(a.center, b.center) <= 110. for a in close for b in previous[3])):
            stamp = time.monotonic()
            remaining = min(deadline, start + 24.) - stamp
            return remaining if stamp < until and remaining >= 1. else FAILED
        previous = sample.copy(), active, now.position, close
    return FAILED
