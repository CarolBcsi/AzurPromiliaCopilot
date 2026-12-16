"""Verify the build action at pedestals where the player arrived facing away."""
import math
import time
from dataclasses import replace

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.combat.team.asset import SLOT_2
from assets.explore.asset import MG_TOTEM_TITLE
from assets.explore.totem_entry.asset import MG_MEADOW_ORNAMENT, MG_MEADOW_TENT
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FIELD_RETREAT_HP
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.data import minigame_spec
from tasks.kibo.plate import has_label, kibo_plates
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG


def _upper_floor(mesh, point, height):
    """PL10222 has both a valley and a platform under the same map pin."""
    layers = [t for t in mesh.candidates(point) if mesh.contains(t, point)]
    if not layers:
        return None
    top = max(layers, key=lambda t: mesh.height(t, point))
    y = float(mesh.height(top, point))
    return y if mesh.tags[top] != WATER_TAG and abs(y - height) < .9 else None


def totem_route_target(ui, target):
    """Aim inside the PL10222 ledge. Keep the original base for interaction and rewards."""
    if (target.ref != 10222 or target.plane != 100000 or game_lang() != 'cn'
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return target
    spec = minigame_spec(target.ref)
    if (not spec or spec.type != 16 or spec.forbid_fly or spec.forbid_mount
            or target != spec.to_route_target()):
        return target
    bases = spec.objects_by_tag('base')
    if len(bases) != 1 or bases[0].spawner != 6040970:
        return target
    base = spec.object_world_pos(bases[0])
    if base[:2] != target.position or abs(base[2] - target.height) > .2:
        return target
    # 00:10 and 00:11: landing .75 m east and 2.21–2.43 m south
    # put the player on the 213.4 m floor below the 255.8 m deck.
    pad = base[0], base[1] + 2.
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return target
    height = _upper_floor(mesh, pad, base[2])
    if (height is None or ui.nav_gate_at(spec.plane, pad) or ui.nav_gate_at(spec.plane, target.position)
            or ui._nav_target_has_roof(spec.plane, pad, height=height)):
        return target

    def clear(point):
        line = walk.line(pad, point)
        if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, pad, point):
            return False
        return all(_upper_floor(mesh, p, base[2]) is not None for p in _samples(pad, point, .25))

    for i in range(16):
        angle = math.tau * i / 16
        if not clear((pad[0] + 1.25 * math.sin(angle), pad[1] + 1.25 * math.cos(angle))):
            return target
    # Check the measured glide corridor as well as a circle around the new aim.
    for south in (2.21, 2.43):
        if not clear((pad[0] + .75, pad[1] - south)):
            return target
    route = mesh.route(pad, target.position, heights=(height, base[2]), radius=.2)
    if route.status != 'mesh' or route.points != [target.position] or not clear(target.position):
        return target
    return replace(target, position=pad, height=height)


def _pedestal_floor(ui, spec, here, base):
    """PL10222 also has a floor 43m below the platform at the same map position."""
    tracked = ui.nav_height_here(here)
    if tracked is None or abs(tracked - base[2]) > 1. or not ui.nav_flight_clear_of_gates(spec.plane, here, base[:2]):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    line = walk.line(here, base[:2])
    if line.water or line.steep or line.is_blocked:
        return False
    for point in (here, *_samples(here, base[:2], .15)):
        if not any(mesh.contains(t, point) and mesh.tags[t] != WATER_TAG
                   and abs(mesh.height(t, point) - base[2]) <= 1. for t in mesh.candidates(point)):
            return False
    route = mesh.route(here, base[:2], heights=(tracked, base[2]), radius=.2)
    return route.status == 'mesh' and route.points == [base[:2]]


def _tent_detail(image, x, y):
    """Two weak card matches at the seams of the large orange challenge tent."""
    template = get_button(MG_MEADOW_TENT).templates[0].image
    h, w = template.shape[:2]
    # Check only the measured relative positions. The complete card
    # window must be inside the icon, including the outermost pixels.
    for dx, dy in ((19, 9), (27, 34)):
        patch = image[y-dy:y-dy+h, x-dx:x-dx+w]
        if patch.shape != template.shape:
            continue
        delta = cv2.absdiff(patch, template)
        if delta.mean() > 8. or delta.max() > 52:
            continue
        detail = patch[dy-9:dy+10, dx-9:dx+10]
        if (delta[dy-9:dy+10, dx-9:dx+10].mean() <= 6.
                and not np.any(cv2.subtract(detail[:, :, 2], detail[:, :, 0]) > 25)
                and cv2.matchTemplate(patch, template, cv2.TM_CCOEFF_NORMED)[0, 0] >= .97):
            return True
    return False


def _side_detail(image, x, y, glyph, level):
    """The small blue ornament beside slot 2. Never ignore the rest of the portrait."""
    if (x, y) != (1163, 195):
        return False
    slot = get_button(SLOT_2).templates[0]
    x1, y1, x2, y2 = slot.area
    badge = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
    if not cv2.matchTemplate(badge, slot.image_luma, cv2.TM_CCOEFF_NORMED)[0, 0] >= .95:
        return False
    # Only the tip at the very right of the apparent level row
    # belongs to the portrait. Any additional level text is a veto.
    bright = level.min(axis=2) > 175
    if not 4 <= bright.sum() <= 6 or bright[1:4, -3:].sum() != bright.sum():
        return False
    template = get_button(MG_MEADOW_ORNAMENT).templates[0].image
    visible = template.max(axis=2) > 0
    if np.count_nonzero(glyph[~visible].min(axis=1) > 175) > 2:
        return False
    delta = cv2.absdiff(glyph, template)[visible]
    return bool(delta.mean() <= 8. and delta.max() <= 38
                and cv2.matchTemplate(glyph, template, cv2.TM_CCOEFF_NORMED,
                                      mask=visible.astype(np.uint8))[0, 0] >= .95)


def _meadow_build_seam(image, x, y):
    """Verify the small tent behind an independently read build row on PL10219."""
    if not (716 <= x <= 760 and 308 <= y <= 340):
        return False
    template = get_button(MG_MEADOW_TENT).templates[0].image
    glyph = image[y-9:y+10, x-9:x+10]
    r, _, b = cv2.split(glyph.astype(np.int16))
    if r.min() < 110 or (r-b).min() < 4 or np.mean(r-b > 55) < .54:
        return False
    bright = image[y-6:y+7, x-40:x-9].min(axis=2) > 175
    # 15:23:42–44: the 57 px tent interior appeared 47–49 px wide.
    # Only the fabric above the white row is visible. Verify the whole
    # candidate window as well as both sides of that visible canopy.
    for w, dx, dy in ((49, 16, 9), (49, 16, 10), (49, 15, 11), (47, 14, 12), (49, 23, 30)):
        u, v = x-dx, y-dy
        if not (713 <= u <= 727 and 303 <= v <= 318):
            continue
        sample = cv2.resize(template, (w, round(w * template.shape[0] / template.shape[1])),
                            interpolation=cv2.INTER_AREA)
        patch = image[v:344, u:u+w]
        if (np.any(patch[:, :, 0] <= patch[:, :, 2])
                or cv2.matchTemplate(patch, sample[:len(patch)], cv2.TM_CCOEFF_NORMED)[0, 0] < .935):
            continue
        detail = sample[dy-9:dy+10, dx-9:dx+10]
        if dy == 30:
            # The orange lower seam at (746,337) is almost solid.
            if (v > 308 or np.mean(r-b > 55) < .84 or not 178 <= bright.sum() <= 214
                    or bright[:, 15:20].any() or min(bright[:, :10].sum(), bright[:, -10:].sum()) < 72):
                continue
        elif (not 119 <= bright.sum() <= 157 or bright[:, :9].any()
              or np.count_nonzero(bright[:, 14:22].sum(axis=0) >= 12) < 3):
            continue
        if cv2.matchTemplate(glyph, detail, cv2.TM_CCOEFF_NORMED)[0, 0] >= (.81 if dy == 30 else .95):
            return True
    return False


def stack_guarded(ui, image, *, meadow=False, build=False):
    """
    Stacking attacks nothing (coordinator 12-15, as main's wind sign d50de867). A special kibo stops the
    visit; a plain wild plate (10219 16:59/09:07: Lv.8 木灵苞 by the meadow) is logged and the entry goes on.
    Enemy bars are checked by each caller and still stop it.
    """

    if ui.field_special_kibo() is not None:
        logger.warning('T16: special kibo in the protection radius, leaving')
        return True
    plates = [p for p in ui.field_kibo_plates() if not hasattr(p, 'icon') or has_label(image, p)]
    if plates or _close_plate(image) or (meadow and _meadow_plate(image, build=build)):
        logger.info('T16: passive wild kibo plate near the pedestal, stacking only')
    return False


def _meadow_plate(image, *, build=False):
    # 09:07:04: the distant Lv.8 plate at (988,244) scored .636.
    # At dusk the same species crossed the pedestal at (695,259).
    # This additional check can only stop a visit.
    for plate in kibo_plates(image, area=(475, 157, 1178, 360), similarity=.47):
        x, y = plate.icon
        glyph = image[y-9:y+10, x-9:x+10]
        level = image[y-6:y+7, x-40:x-9]
        if (np.count_nonzero(glyph.min(axis=2) > 175) >= 8
                and np.count_nonzero(level.min(axis=2) > 175) >= 4):
            # 14:02:54: .565 and .522 on the tent, .496 on the portrait.
            # Exclude only the verified pixels of this individual hit.
            if plate.similarity < .60 and (_tent_detail(image, x, y) or _side_detail(image, x, y, glyph, level)):
                continue
            if build and plate.similarity < .54 and _meadow_build_seam(image, x, y):
                continue
            return True
    return False


def _meadow_entry(ui, spec, base):
    """Turn once from the measured northwest landing. Check a fresh exact build pair before any tap."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if spec != minigame_spec(10219) or base != (-276.631, -507.357, 128.426):
        return False
    previous = None
    stepped = False
    for _ in ui.loop(skip_first=False, timeout=Timer(9., count=5)):
        stamp = time.monotonic()
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main()
                or ui.appear(POPUP_CONFIRM) or ui.appear(MG_TOTEM_TITLE) or ui._mg_is_challenge_hud()
                or ui.is_flying() or ui.is_mounted() or ui.is_field_combat() or ui.is_auto_fighting()
                or ui.is_combo() or ui.is_field_locked_on(image)
                or not ui.is_hp_bar() or not ui.hp_ratio() > FIELD_RETREAT_HP
                or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=True)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None or fix.rotation is None
                or not all(map(math.isfinite, (*here, fix.camera, fix.rotation)))
                or not fix.similarity >= .68 or not fix.inlier >= .42 or abs(angle_diff(fix.camera, 335.)) > 12.
                or ui.nav_gate_at(spec.plane, here) or ui.nav_gate_at(spec.plane, base[:2])
                or not _pedestal_floor(ui, spec, here, base)
                or stack_guarded(ui, image)):
            return False
        gap = math.dist(here, base[:2])
        direction = bearing(here, base)
        error = abs(angle_diff(direction, fix.rotation))
        if not .65 <= gap <= 1.78 or abs(angle_diff(direction, 148.)) > 17.:
            return False
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if image is not ui.device.image:
            return False
        # Refuse the entire visit if demolition, reset or an unrelated
        # action is present, even outside the central interaction strip.
        if rows and (len(rows) != 1 or rows[0].ocr_text.strip() != '搭建祖赞卡之梯'
                     or not rows[0].score >= .9 or math.dist(rows[0].center, (849, 364)) > 10.):
            return False
        if stack_guarded(ui, image, meadow=True, build=bool(rows)) or image is not ui.device.image:
            return False
        if time.monotonic() - stamp > .65:
            # A slow reading cannot authorise movement or a click. Only
            # wait for another fresh pair on a positively identified row.
            if not rows:
                return False
            previous = None
            continue
        sample = image[120:540:8, 240:1060:8]
        stable = (previous and 0. < stamp - previous[0] <= 1.6 and math.dist(previous[1], here) <= .25
                  and abs(angle_diff(previous[2], fix.camera)) < 8. and abs(angle_diff(previous[3], fix.rotation)) < 12.
                  and np.count_nonzero(cv2.absdiff(sample, previous[4]).max(axis=2) > 20) >= 8)
        if rows:
            # 15:23:42: at the measured stance, facing away (the camera looked at the base past the
            # hero's face), the exact build row stood at (849,364) on all four frames. The game offers
            # it in reach whatever the facing; the stable exact row is enough.
            if stable and previous[5] and math.dist(previous[5], rows[0].center) <= 6.:
                ui.device.click(rows[0].button)
                return True
        elif not stepped:
            if (math.dist(here, (-277.6, -506.04)) > .2 or not 1.55 <= gap <= 1.75 or error < 155.):
                return False
            if stable and not previous[5]:
                logger.info(f'T16 pl=10219: turn from {here} towards the base at {direction:.0f}°')
                walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, 125)
                stepped, previous = True, None
                continue
        previous = stamp, here, fix.camera, fix.rotation, sample.copy(), rows[0].center if rows else None
    return False


def _east_tent(image):
    """The tent over the upper deck is about half as wide as at the meadow."""
    tile = get_button(MG_MEADOW_TENT).templates[0].image_luma
    gray = cv2.cvtColor(image[210:259, 866:918], cv2.COLOR_RGB2GRAY)
    for scale in (.46, .44):
        icon = cv2.resize(tile, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, icon, cv2.TM_CCOEFF_NORMED))
        centre = 866+x+icon.shape[1]//2, 210+y+icon.shape[0]//2
        if score >= .84 and math.dist(centre, (890, 235)) <= 5.:
            return True
    return False


def _east_distance(row):
    """The right edge of the OCR column can clip the 108m distance to its first two digits."""
    return (row.ocr_text.strip() in ('10', '108m') and row.score >= .95
            and math.dist(row.center, (983, 482)) <= 6.)


def _build_row_in_reach(ui, spec, base):
    """
    16:10 (wave 13a): at (-277.5,-506.6), 1.1 m from the base, the hero faced away and no row came at all.
    When nothing is offered, walk in, face the base once with a short step and read again.
    """
    seen = []
    if _read_build(ui, spec, base, seen):
        return True
    if seen or not ui.is_in_main():
        return False
    # 20:56 (mg-altar7): a drop landing 1.76 m off showed no row at all with the earlier round's tower
    # standing, and the facing step is a no-op beyond 1.6 m. Walk in to ~1 m first, then face the base.
    logger.info(f'T16 pl={spec.id}: no row by the base, walking in and facing it')
    ui._mg_move_to(spec.plane, base, threshold=1.0, allow_fly=False, timeout=8.)
    ui._mg_face_nearby(base)
    return _read_build(ui, spec, base, seen)


def _read_build(ui, spec, base, seen):
    """
    PL10219 08:19 (wave cl): at (-277.55,-505.91), 1.7 m from the base, the exact 搭建祖赞卡之梯 row was
    already offered, but the meadow entry wanted the camera at 335±12 and saw 321. The row is the game's
    own word that the pedestal is in reach: two reads of the sole build row in its slot, no 拆除/重置, open it.
    """
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(2.5, count=3)):
        image = ui.device.image
        if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.appear(MG_TOTEM_TITLE) or ui._mg_is_challenge_hud() or ui.is_flying() or ui.is_mounted()
                or ui.is_field_combat() or enemy_bars(image) or stack_guarded(ui, image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        if (fix.position is None or not getattr(fix, 'local', True) or fix.plane != spec.plane
                or math.dist(fix.position, base[:2]) > 2.5):
            return False
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if image is not ui.device.image:
            return False
        texts = [(r.ocr_text or '').strip() for r in rows]
        # 08:14:03 (mg-altar7): a wild plate's 'Lv.8' counted as an offered row and the walk-in was skipped.
        seen.extend(t for t in texts if '祖赞卡' in t or '宝箱' in t)
        if any(w in t for t in texts for w in ('拆除', '重置', '重新搭建')):
            return False
        builds = [r for r, t in zip(rows, texts) if t == '搭建祖赞卡之梯']
        if (len(builds) != 1 or getattr(builds[0], 'score', 1.) < .9
                or not (770 <= builds[0].center[0] <= 935 and 300 <= builds[0].center[1] <= 428)):
            previous = None
            continue
        row = builds[0]
        if previous is not None and math.dist(previous, row.center) <= 6.:
            logger.info(f'T16 pl={spec.id}: build row in reach at {fix.position}, opening it')
            ui.device.click(row.button)
            return True
        previous = row.center
    return False


def face_pedestal(ui, spec, base):
    """An empty row may allow one short turn on foot. Only the exact build row permits a tap."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    bases = spec.objects_by_tag('base')
    if (game_lang() != 'cn' or spec.type != 16 or spec.plane != 100000 or spec.id not in (10219, 10222, 10223)
            or len(bases) != 1 or bases[0].spawner != 6040970
            or spec.object_world_pos(bases[0]) != base or not ui._has_nav_context()):
        return False
    if spec.id == 10219 and _build_row_in_reach(ui, spec, base):
        return True
    if spec.id == 10219:
        return _meadow_entry(ui, spec, base)
    stepped = False
    deck_turn = False
    deck_view = None
    previous = last_view = None
    for _ in ui.loop(skip_first=False, timeout=Timer(9., count=5)):
        stamp = time.monotonic()
        image = ui.device.image
        if (getattr(ui.device.image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main()
                or ui.appear(POPUP_CONFIRM) or ui.appear(MG_TOTEM_TITLE)
                or ui._mg_is_challenge_hud() or ui.is_flying() or ui.is_mounted() or ui.is_field_combat()
                or ui.is_combo() or ui.is_auto_fighting() or enemy_bars(ui.device.image)):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=True)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.similarity < .68 or fix.inlier < .42
                or math.dist(here, base[:2]) > 2.2 or stack_guarded(ui, ui.device.image)
                or not _pedestal_floor(ui, spec, here, base)):
            return False
        view = ui.device.image[120:540:8, 240:1060:8].tobytes()
        if view == last_view:
            continue
        last_view = view
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if image is not ui.device.image:
            return False
        if any(word in row.ocr_text for row in rows for word in ('拆除', '重置', '重新搭建')):
            return False
        actions = [r for r in rows if 770 <= r.center[0] <= 935 and 300 <= r.center[1] <= 428]
        if deck_turn:
            if (ui.is_field_locked_on() or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.
                    or ui.joystick.is_down or fix.rotation is None or fix.camera is None
                    or math.dist(here, deck_view[0]) > 1.3 or abs(angle_diff(fix.camera, 140.)) > 8.
                    or ui.nav_gate_at(spec.plane, here) or time.monotonic()-stamp > 1.25
                    or len(rows)-len(actions) > 1 or any(not _east_distance(r) for r in rows if r not in actions)):
                return False
            if actions and (actions[0].score < .95 or abs(angle_diff(bearing(here, base), fix.rotation)) > 25.
                            or not .65 <= math.dist(here, base[:2]) <= 1.8):
                return False
        # 17:02:12: direction to the pedestal was 200°, facing 296°.
        # The clipped distance at x=983 is outside the interaction list.
        # Verify the tent against the upper deck before turning. A turn
        # never consumes a previous observation of the build prompt.
        if (spec.id == 10222 and not stepped and not actions and math.dist(here, (648.70, -257.31)) <= .16
                and fix.camera is not None and abs(angle_diff(fix.camera, 140.)) <= 4.
                and fix.rotation is not None and abs(angle_diff(fix.rotation, 296.)) <= 4.):
            if (spec != minigame_spec(10222) or not (fix.similarity >= .92 and fix.inlier >= .62)
                    or not 1.88 <= math.dist(here, base[:2]) <= 2.15 or ui.joystick.is_down
                    or not 90. <= abs(angle_diff(bearing(here, base), fix.rotation)) <= 104.
                    or ui.is_field_locked_on() or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.
                    or ui.nav_gate_at(spec.plane, here) or ui.nav_gate_at(spec.plane, base[:2])
                    or _upper_floor(ui.nav_walk(spec.plane).mesh, here, base[2]) is None
                    or len(rows) > 1 or any(not _east_distance(r) for r in rows)):
                return False
            previous = None
            if not _east_tent(image) or time.monotonic()-stamp > 1.25:
                deck_view = None
                continue
            sample = cv2.resize(image[120:540, 240:1060], (103, 53), interpolation=cv2.INTER_AREA)
            if (deck_view and .12 <= stamp-deck_view[1] <= 1.8 and math.dist(here, deck_view[0]) <= .12
                    and abs(angle_diff(fix.camera, deck_view[2])) <= 3.
                    and np.count_nonzero(cv2.absdiff(sample, deck_view[3]).max(axis=2) > 10) >= 12):
                heading = bearing(here, base) - fix.camera - GotoController.CONE_OFFSET
                logger.info(f'T16 pl=10222: face the upper pedestal after confirming the tent at {here}')
                walk_pulse(ui.device, heading, 160)
                stepped = deck_turn = True
            else:
                deck_view = here, stamp, fix.camera, sample
            continue
        if not deck_turn:
            deck_view = None
        rows = actions
        stable = (previous and math.dist(previous[0], here) <= .25 and fix.camera is not None
                  and previous[2] is not None and abs(angle_diff(previous[2], fix.camera)) < 8.)
        if rows:
            if (len(rows) != 1 or ''.join(rows[0].ocr_text.split()) != '搭建祖赞卡之梯'
                    or math.dist(rows[0].center, (849, 364)) > 15.):
                return False
            reading = None
            if deck_turn:
                sample = cv2.resize(image[120:540, 240:1060], (103, 53), interpolation=cv2.INTER_AREA)
                reading = stamp, sample
                if stable and previous[3]:
                    when, old = previous[3]
                    stable = (.12 <= stamp-when <= 1.8
                              and np.count_nonzero(cv2.absdiff(sample, old).max(axis=2) > 10) >= 12)
            if stable and previous[1] and math.dist(previous[1], rows[0].center) <= 6.:
                ui.device.click(rows[0].button)
                return True
            previous = here, rows[0].center, fix.camera, reading
            continue
        # PL10222 camera 125° -> 230° left the player's arrow at 308–315°,
        # facing away from the base at 176°. PL10223 had the same 172° error.
        if stepped or fix.camera is None or fix.rotation is None:
            previous = None
            continue
        direction = bearing(here, base[:2])
        gap = math.dist(here, base[:2])
        # 15:22:55 PL10222: after walking back from the eastern edge
        # the last step left a 1.99 m gap, still facing away from the base.
        eastern = (spec.id == 10222 and math.dist(here, (648.62, -257.35)) <= .28
                   and 1.75 <= gap <= 2.15 and abs(angle_diff(fix.camera, 124.)) <= 8.
                   and abs(angle_diff(fix.rotation, 311.)) <= 8.
                   and _upper_floor(ui.nav_walk(spec.plane).mesh, here, base[2]) is not None)
        if not ((.45 <= gap <= 1.55 or eastern) and abs(angle_diff(direction, fix.rotation)) >= 110.):
            previous = None
            continue
        if eastern and (ui.nav_gate_at(spec.plane, here) or ui.nav_gate_at(spec.plane, base[:2])
                        or ui.is_field_locked_on() or not ui.is_hp_bar() or not ui.hp_ratio() > FIELD_RETREAT_HP):
            return False
        if stable and previous[3] is not None and abs(angle_diff(previous[3], fix.rotation)) < 12.:
            if eastern and math.dist(previous[0], here) > .12:
                previous = None
                continue
            duration = 110 if gap < .8 else 160
            # PL10223 00:12:30: a 160ms reversal moved .95m from a
            # 1.01m gap. Facing error went from 4° mid-turn to 66° at rest.
            if spec.id == 10223 and .8 <= gap <= 1.15 and abs(angle_diff(direction, fix.camera)) >= 145.:
                duration = 80
            logger.info(f'T16 pl={spec.id}: facing {fix.rotation:.0f}°, turn on foot towards {direction:.0f}° '
                        f'from {gap:.2f}m for {duration}ms')
            walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, duration)
            stepped = True
            previous = None
            continue
        previous = here, None, fix.camera, fix.rotation
    return False
