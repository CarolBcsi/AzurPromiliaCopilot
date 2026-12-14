"""PL10114. Look at the first plant from the measured eastern landing, without crossing the sprite."""
import math
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.wind_contact import _fresh, _quiet, entry_risk
from tasks.explore.minigames.wind_melody import _columns, _lane, _rows, _surface
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import SKIP

LANDING = (10.79, 713.84)


def face_first(ui, spec, start):
    """True after one camera turn. None leaves the ordinary prompt search intact."""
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
    prior = None
    for _ in ui.loop(skip_first=False, timeout=Timer(4., count=2)):
        stamp = time.monotonic()
        image = ui.device.image
        if (not _quiet(ui) or ui.appear(GET_REWARD) or ui.joystick.is_down or ui.nav_interrupted()
                or ui.is_world_dead() or not .98 <= ui.hp_ratio() <= 1.):
            return SKIP
        fix = ui.minimap.update(image, rotation=True)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or fix.camera is None or fix.rotation is None
                or not all(map(math.isfinite, (*p, fix.camera, fix.rotation)))
                or not (fix.similarity >= .86 and fix.inlier >= .6) or math.dist(p, LANDING) > .3
                or ui.nav_gate_at(spec.plane, p) or entry_risk(ui)):
            return SKIP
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
