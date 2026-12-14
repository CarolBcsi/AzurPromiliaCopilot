"""PL10114. Look at the first plant from the measured eastern landing, without crossing the sprite."""
import math
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from module.base.lang import game_lang
from tasks.explore.minigames.chick_camera import _cones
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.wind_contact import _fresh, _quiet, entry_risk
from tasks.explore.minigames.wind_melody import _columns, _lane, _rows, _surface
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import SKIP

LANDING = (10.79, 713.84)


def _coast_view(ui, spec, walk, origin, fix, image, first):
    """05:07:52. The last 0.66 m of braking brought the hero into range without a readable arrow."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT
    from tasks.explore.minigames.wind_chime import _sprite_badge

    p = fix.position
    if (not (fix.similarity >= .91 and fix.inlier >= .75) or abs(angle_diff(fix.camera, 109.)) > 5.
            or not 1.48 <= math.dist(origin, spec.pos[:2]) <= 1.82 or ui.device.image is not image):
        return None
    gap = math.dist(p, origin)
    if gap <= .12 and fix.rotation is None:
        # The sign had not finished entering the view on the arrival frame.
        return False
    if (not .45 <= gap <= .85 or not .8 <= math.dist(p, spec.pos[:2]) <= 1.2
            or abs(angle_diff(bearing(origin, p), bearing(origin, spec.pos))) > 13.
            or not _sprite_badge(image) or _columns(image)):
        return None
    y = _surface(walk.mesh, p, spec.id)
    tracked = ui.nav_height_here(p)
    if (y is None or tracked is None or not abs(y - spec.pos[2]) <= .55 or not abs(y - tracked) <= .55
            or not _lane(ui, spec, walk, origin, p) or not _lane(ui, spec, walk, p, first[:2])):
        return None
    inner, _ = _cones(ui.minimap, image, fix)
    if inner is None or not abs(angle_diff(inner, fix.camera)) <= 6.:
        return None
    rows = OCR_MG_INTERACT.detect_and_ocr(image)
    if (len(rows) != 1 or rows[0].ocr_text != '调查' or not rows[0].score >= .95
            or math.dist(rows[0].center, (808, 364)) > 8.):
        return None
    return rows[0].center


def face_first(ui, spec, start):
    """True requests strict new investigation reads, after one turn or a confirmed coast into range."""
    from tasks.explore.minigames.wind_chime import _sprite_badge, flowers

    if (spec.id != 10114 or spec.plane != 100000 or spec.type != 6 or game_lang() != 'cn'
            or spec != minigame_spec(10114) or start != spec.pos or ui._has_nav_context() is not True
            or not isinstance(ui.minimap.position, tuple) or not math.dist(ui.minimap.position, LANDING) <= .3):
        return None
    path = flowers(spec)
    if (not path or path[0] != (4.799, 717.519, 106.412)
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('qikbo')] != [start]):
        return SKIP
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return SKIP
    origin = ui.minimap.position
    prior = prompt = None
    for _ in ui.loop(skip_first=False, timeout=Timer(4., count=2)):
        stamp = time.monotonic()
        image = ui.device.image
        if (not _quiet(ui) or ui.appear(GET_REWARD) or ui.joystick.is_down or ui.nav_interrupted()
                or ui.is_world_dead() or not .98 <= ui.hp_ratio() <= 1.):
            return SKIP
        fix = ui.minimap.update(image, rotation=True)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or fix.camera is None
                or not all(map(math.isfinite, (*p, fix.camera)))
                or (fix.rotation is not None and not math.isfinite(fix.rotation))
                or not (fix.similarity >= .86 and fix.inlier >= .6)
                or ui.nav_gate_at(spec.plane, p) or entry_risk(ui)):
            return SKIP
        if fix.rotation is None or math.dist(p, LANDING) > .3 or prompt is not None:
            if prior is not None:
                return SKIP
            centre = _coast_view(ui, spec, walk, origin, fix, image, path[0])
            if centre is None or image is not ui.device.image or time.monotonic() - stamp > 1.:
                return SKIP
            if centre is False:
                if prompt is not None:
                    return SKIP
                continue
            sample = _fresh(image, prompt[4] if prompt else None)
            if sample is None:
                continue
            if (prompt and .1 <= stamp - prompt[0] <= 1.8 and math.dist(prompt[1], p) <= .15
                    and abs(angle_diff(prompt[2], fix.camera)) <= 5. and math.dist(prompt[3], centre) <= 4.):
                if not _quiet(ui) or entry_risk(ui) or ui.device.image is not image:
                    return SKIP
                # Never turn or use either rectangle here. _read_entry and
                # Melody.investigate each need their own new pair after this.
                logger.info(f'T06 pl=10114: recheck the investigation after coasting to {p}')
                return True
            prompt = stamp, p, fix.camera, centre, sample
            continue
        if (abs(angle_diff(fix.camera, 115.)) > 8. or abs(angle_diff(fix.rotation, 113.)) > 8.
                or abs(angle_diff(bearing(p, start), fix.rotation)) < 140. or not _sprite_badge(image)):
            return None if prior is None else SKIP
        floor = _surface(mesh, p, spec.id)
        tracked = ui.nav_height_here(p)
        if (floor is None or not abs(floor - start[2]) <= .55
                or (tracked is not None and not abs(floor - tracked) <= 1.)
                or not _lane(ui, spec, walk, p, path[0][:2]) or _columns(image)):
            return SKIP
        if _rows(image):
            return None
        sample = _fresh(image, prior[3] if prior else None)
        if sample is None:
            continue
        if (prior and 0. < stamp - prior[0] <= 1.8 and math.dist(prior[1], p) <= .15
                and abs(angle_diff(prior[2], fix.camera)) <= 5.):
            # At 14:46:50 the central interaction strip was empty twice.
            # Never keep a pre-turn rectangle or accept a stale/obscured view.
            if (not _quiet(ui) or entry_risk(ui) or image is not ui.device.image or time.monotonic() - stamp > 1.):
                return SKIP
            error = angle_diff(bearing(p, path[0]), fix.camera + GotoController.CONE_OFFSET)
            logger.info(f'T06 pl=10114: turn towards the first plant from the east at {p}')
            ui.joystick.camera_turn(max(-82., min(82., .78 * error)))
            return True
        prior = stamp, p, fix.camera, sample
    return SKIP
