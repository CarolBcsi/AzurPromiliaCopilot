"""PL12081: line up the descent before the delayed turn sends the mount east of seed two."""
import math

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


class SecondDescent:
    """Steering and braking hints only. The flight loop owns the counter, retry and deadline."""

    @classmethod
    def for_course(cls, course, *, took_off):
        from tasks.explore.minigames.race import Course

        if took_off or course.kind != 0 or len(course.seeds) != 14 or game_lang() != 'cn':
            return None
        spec = minigame_spec(12081)
        if not spec or spec.plane != 100000 or course != Course.from_spec(spec):
            return None
        first, second = course.seeds[:2]
        if not (15. <= math.dist(first[:2], second[:2]) <= 16. and 5.5 <= first[2] - second[2] <= 6.):
            return None
        return cls(first[:2], second[:2])

    def __init__(self, first, second):
        self.first = first
        self.second = second
        self.course_yaw = bearing(first, second)
        self.confirmed = False
        self.beyond = False
        self.last = None
        self.braked = False
        self.held_third = False

    def wait_third(self, ui, course, timer, stick, previous, fix, dt, height, now, deadline):
        """One stationary recheck on the slope, without changing the race deadline or pickup count."""
        from tasks.explore.minigames.race_descent_hold import clear_slope

        stick.release()
        stick.fly_vertical_release()
        if self.held_third or self.second != course.seeds[1][:2]:
            return None
        self.held_third = True
        return clear_slope(ui, course, timer, previous, fix, dt, height, now, deadline)

    @staticmethod
    def _controls(ui, fix):
        from tasks.explore.minigames.race import _active

        return (getattr(fix, 'plane', None) == 100000 and fix.local and fix.position is not None
                and fix.camera is not None and math.isfinite(fix.camera) and fix.similarity >= .68 and fix.inlier >= .42
                and ui.is_in_main() and not ui.appear(POPUP_CONFIRM) and not ui.is_field_combat() and _active(ui)
                and ui.is_mounted() and ui.is_flying() and ui.is_fly_up_visible() and not ui.is_fly_up_locked())

    def _along(self, point):
        """Signed progress along the inbound leg relative to the second seed."""
        return sum((p - b) * (b - a) for p, a, b in zip(point, self.first, self.second)) / math.dist(
            self.first, self.second)

    def steer(self, ui, fix, previous, dt, index, score, retried, aim, run):
        from tasks.explore.minigames.race import crossed

        self.last = None
        if index not in (0, 1) or score != index or not self._controls(ui, fix):
            return aim, run
        here = fix.position
        d1, d2 = math.dist(here, self.first), math.dist(here, self.second)
        if index == 1 and self.confirmed and d2 <= 8.:
            self.last = here
            if not retried and self._along(here) > 2.4:
                self.beyond = True
            if retried and self.braked:
                return bearing(here, self.second), False
            return aim, False
        if previous is None or retried or not .3 <= dt <= 1.3:
            return aim, run
        speed = math.dist(previous, here) / dt
        if not 3. <= speed <= 12. or abs(angle_diff(bearing(previous, here), self.course_yaw)) > 28.:
            return aim, run
        if index == 0:
            # At 5.48 m the line to #2 still passes 1.31 m from #1.
            # Only change the horizontal aim. Do not start descending to #2.
            if (3.5 <= d1 <= 6. and math.dist(previous, self.first) > d1 + 1.
                    and crossed(here, self.second, self.first, radius=1.5, max_span=22.)):
                return bearing(here, self.second), False
            return aim, run
        if d1 > 2.4 or not 12. <= d2 <= 18. or self.confirmed:
            return aim, run
        # The confirmed 1/14 read took .55 s. Estimate the next bearing
        # after that delay, with at most four metres of forward carry.
        self.confirmed = True
        scale = min(.55, 4. / speed) / dt
        ahead = tuple(p + (p - q) * scale for p, q in zip(here, previous))
        direct = bearing(here, self.second)
        correction = angle_diff(bearing(ahead, self.second), direct)
        return (direct + max(-12., min(12., correction))) % 360., False

    def return_crossing(self, ui, fix, previous, dt, score, stable):
        """Brake on a verified return chord. A geometric crossing is never a pickup."""
        from tasks.explore.minigames.race import crossed

        if (not self.confirmed or not self.beyond or self.braked or score != 1 or not stable
                or previous is None or self.last != previous or not .3 <= dt <= 1.15 or not self._controls(ui, fix)):
            return False
        here = fix.position
        if (not 2.4 <= math.dist(previous, self.second) <= 6. or not 2.4 <= math.dist(here, self.second) <= 6.
                or not self._along(previous) > 0. > self._along(here)
                or abs(angle_diff(bearing(previous, here), self.course_yaw + 180.)) > 35.
                or not crossed(previous, here, self.second, radius=2.2, max_span=min(8., dt * 12.))):
            return False
        self.braked = True
        logger.info('T02 pl=12081: back across seed 2 at 1/14, brake and recheck the counter')
        return True
