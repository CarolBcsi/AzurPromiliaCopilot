"""PL10107: stop climbing as the first orb drops past the rider on the HUD."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_ascent import _marker_centre
from tasks.explore.minigames.race_river import _flying, _valid
from tasks.map.resource.resource import angle_diff, bearing


class FirstClimb:
    """Release ascent only. No downward input and no changes to position, height or score."""

    @classmethod
    def for_course(cls, course):
        from tasks.explore.minigames.race import Course

        if (game_lang() != 'cn' or course.kind != 1 or len(course.seeds) != 22
                or course != Course.from_spec(minigame_spec(10107))
                or course.seeds[0] != (-111.76, 649.63, 157.728)):
            return None
        return cls(course.seeds[0][:2])

    def __init__(self, point):
        self.point = point
        self.start = None
        self.stopped = False

    def check(self, ui, fix, previous, now, dt, ascending):
        if self.stopped:
            return True if _valid(fix) and _flying(ui) else None
        if (not _valid(fix) or not fix.similarity >= .9 or not fix.inlier >= .62
                or abs(angle_diff(fix.camera, 113.)) > 8.):
            self.start = None
            return False
        p = fix.position
        gap = math.dist(p, self.point)
        image = ui.device.image
        if (not self.start and math.dist(p, (-134.12, 660.1)) <= .55 and 24. <= gap <= 25.5):
            marker = _marker_centre(image)
            if marker and math.dist(marker, (655, 132)) <= 6.:
                self.start = now, p, marker
            return False
        if (not self.start or not ascending or previous is None or not 1.4 <= now-self.start[0] <= 4.
                or not .18 <= dt <= 1. or not 12. <= gap <= 18.
                or not .5 <= math.dist(previous, p) <= min(5.5, 10.*dt)
                or math.dist(previous, self.point) < gap+.45
                or abs(angle_diff(bearing(self.start[1], p), bearing(p, self.point))) > 10.):
            return False
        marker = _marker_centre(image)
        # 01:38:42 the disc reached y=305 at 16.68 m, then y=436 at
        # 12.98 m and the bottom edge at 9.52 m. A successful pass
        # still had it at y=166 at 13.43 m. The range is vertical too.
        if (not marker or abs(marker[0] - self.start[2][0]) > 25
                or not 280 <= marker[1] <= 470 or marker[1] - self.start[2][1] < 145):
            return False
        if (not _flying(ui) or ui.nav_gate_at(100000, p)
                or not ui.nav_flight_clear_of_gates(100000, p, self.point) or ui.device.image is not image):
            return None
        self.stopped = True
        return True
