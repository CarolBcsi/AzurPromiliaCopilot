"""Keep a pursuit of PL20286's guards inside their own camp."""
import math
import time

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.combat.field import ENEMY_TOP_BAR_Y, FAR_BAR_HEIGHT
from tasks.map.control.waypoint import GotoController
from tasks.map.world.world import FAILED

# The first observed territory warning. The boss can follow the party
# back into the camp, so this never replaces the boss and plate checks.
TERRITORY = (727.5, 13.7)


class PursuitStopped(Exception):
    """End this encounter without issuing another input or claiming a reward."""

    def __init__(self, reason, result=FAILED):
        super().__init__(reason)
        self.result = result


def _room_to_follow(fix, guard, bars):
    here = fix.position
    if math.dist(here, TERRITORY) <= 8.:
        return False
    if not bars or any(b.y <= ENEMY_TOP_BAR_Y or b.h > FAR_BAR_HEIGHT or b.y >= 300 for b in bars):
        # Two late frames were 4.2 m apart without another joystick
        # input. Keep that much room inside the 12 m limit.
        return math.dist(here, guard) <= 7.8
    if fix.camera is None or not math.isfinite(fix.camera):
        return False
    # Match FieldCombat.field_far_walk's 0.6 s step, allowing for coast.
    # From (733.84, 4.7) the last step at 345 degrees led into the
    # northwest corner, 6.6 m from the prior territory warning.
    dx = max(-1., min(1., (bars[0].center[0] - 640) / 320.))
    angle = math.radians(fix.camera + GotoController.CONE_OFFSET) + math.atan(dx)
    x, z = math.sin(angle), math.cos(angle)
    along = (TERRITORY[0] - here[0]) * x + (TERRITORY[1] - here[1]) * z
    step = max(0., min(5., along))
    closest = here[0] + step * x, here[1] + step * z
    end = here[0] + 5. * x, here[1] + 5. * z
    return math.dist(end, guard) <= 12. and math.dist(closest, TERRITORY) > 8.


class CampPursuit:
    """Only installed for a validated CN encounter with group 6418."""

    def __init__(self, spec, guard):
        self.plane = spec.plane
        self.guard = guard[:2]
        self.since = None
        self.holds = 0

    def hold(self, ui, bars):
        """Consume an unsafe frame before FieldCombat can walk or fall through to a skill."""
        from tasks.explore.minigames.camps import _close_plate, _protected

        stamp = time.monotonic()
        if self.since is not None and stamp - self.since >= 3.:
            ui.control_release()
            raise PursuitStopped('no safe pursuit inside the guard area')
        released = False
        if ui.is_in_main() and not ui.appear(POPUP_CONFIRM) and not ui.is_flying() and not ui.is_mounted():
            # The existing observer aborts on a boss or a boundary crossing.
            # It is not called when a cut-in hides the minimap completely.
            fix = ui.minimap.update(ui.device.image, rotation=False)
            safe = (fix.local and fix.plane == self.plane and fix.position is not None
                    and fix.similarity >= .68 and fix.inlier >= .42
                    and math.dist(fix.position, self.guard) <= 12. and _room_to_follow(fix, self.guard, bars))
            if not safe:
                # Don't keep a held attack down during the plate scan.
                ui.control_release()
                released = True
            if _protected(ui) or _close_plate(ui.device.image):
                if not released:
                    ui.control_release()
                raise PursuitStopped('protected kibo or plate', 'avoid')
            if safe and time.monotonic() - stamp <= .5:
                self.since = None
                return False
        if not released:
            ui.control_release()
        self.holds += 1
        if self.since is None:
            self.since = stamp
            logger.info('T12 pl=20286: waiting for the guards inside the camp')
        # A total cap also bounds alternating safe and blocked frames.
        if self.holds >= 6 or time.monotonic() - self.since >= 3.:
            raise PursuitStopped('no safe pursuit inside the guard area')
        return True
