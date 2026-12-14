"""T05 entry. The 奇波变身 row is only offered while the chick is in front of the player."""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

# PL20011 09:34, PL10104 09:28, PL20010 09:33 and PL10101 16:56 all stopped
# 1.1-2.3 m from the chick with it 94-133° off the facing, and no row in any
# frame. The PL10104 arrival frame showed the row while the character was
# still turning, gone 0.6 s later at 94°.
REACH = 3.6
STOP = 1.6


def _steady(ui, spec):
    """Two local fixes of a standing character on an unchanged camera."""
    previous = None
    for _ in ui.loop(skip_first=False, timeout=2.5):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui._mg_is_challenge_hud():
            return None
        fix = ui.minimap.update(ui.device.image, rotation=False)
        camera = getattr(fix, 'camera', None)
        if (fix.position is None or getattr(fix, 'plane', spec.plane) != spec.plane
                or not getattr(fix, 'local', True) or camera is None
                or fix.similarity < .68 or fix.inlier < .42):
            previous = None
            continue
        if (previous is not None and math.dist(previous.position, fix.position) <= .2
                and abs(angle_diff(previous.camera, camera)) <= 8.):
            return fix
        previous = fix
    return None


def pulse_ms(distance):
    """Turn towards the chick and stop short of its body, still inside the three-metre range."""
    travel = distance - STOP - MotionModel.COAST_WALK
    return round(1000 * min(.55, max(.12, travel / MotionModel.WALK_SPEED)))


def face_chick(ui, spec, chick):
    """Walk a short step straight at the chick so it is ahead of the player, then read the row twice."""
    from tasks.combat.enemy import enemy_bars
    from tasks.explore.minigames.camps import _close_plate, _protected
    from tasks.explore.minigames.chick import _tap_transform

    bird = spec.object_world_pos(chick)
    for attempt in range(2):
        fix = _steady(ui, spec)
        if fix is None:
            return False
        image = ui.device.image
        if (ui.is_mounted() or ui.is_flying() or ui.is_auto_fighting() or ui.is_combo()
                or _protected(ui) or _close_plate(image) or enemy_bars(image)):
            return False
        distance = math.dist(fix.position, bird[:2])
        if not .6 <= distance <= REACH:
            return False
        heading = bearing(fix.position, bird) - fix.camera - GotoController.CONE_OFFSET
        duration = pulse_ms(distance)
        logger.info(f'T05 pl={spec.id}: face the chick from {fix.position}, {distance:.2f}m, '
                    f'stick={heading:.0f}, duration={duration}ms')
        walk_pulse(ui.device, heading, duration)
        ui._mg_settle(.6)
        if _tap_transform(ui, spec):
            return True
    return False
