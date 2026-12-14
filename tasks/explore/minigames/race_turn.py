"""Reduce horizontal speed on a measured oblique return to an uncollected orb."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_river import _clear, _flying, _valid
from tasks.map.control.waypoint import FlyMotion
from tasks.map.resource.resource import angle_diff, bearing


def inside_turn(distance, speed, error, interval, lag):
    """Reserve one frame of travel before the turn. This test never identifies a pickup."""
    # 10077: after the retry the median bend radius was 5.49 m
    # at 8.35 m/s. 10041 had a similar 5.73 m bend at 8.19 m/s.
    radius = speed / math.radians(90.)
    return error >= 45. and distance <= radius + speed * (interval + lag)


class RetryTurn:
    @classmethod
    def for_course(cls, course, index):
        from tasks.explore.minigames.race import Course

        # 10107: P went around seed two twice at 7.85 m/s with a
        # 5.19 m bend radius. The late camera readings were 116–119°.
        pose = {
            (1, 22, 1): (10107, 118.),
            (1, 13, 4): (10077, 164.),
            (2, 16, 4): (10041, 6.),
        }.get((course.kind, len(course.seeds), index))
        if not pose or game_lang() != 'cn':
            return None
        pid, camera = pose
        spec = minigame_spec(pid)
        if not spec or spec.plane != 100000 or course != Course.from_spec(spec):
            return None
        return cls(pid, course.seeds[index], index, camera)

    def __init__(self, pid, seed, index, camera):
        self.pid = pid
        self.seed = seed
        self.index = index
        self.camera = camera
        self.previous = None

    def observe(self, ui, fix, previous, now, dt, height, score, run):
        """Only the ordinary retry calls this. Return None to stop, or the requested stick speed."""
        from tasks.explore.minigames.race import crossed

        prior, self.previous = self.previous, None
        image = ui.device.image
        if (score != self.index or getattr(image, 'shape', None) != (720, 1280, 3)
                or not _valid(fix) or not (fix.similarity >= .9 and fix.inlier >= .6)
                or not abs(height - self.seed[2]) <= 1.15 or not .2 <= dt <= 1.2):
            return run
        here, camera = fix.position, fix.camera
        distance = math.dist(here, self.seed[:2])
        if not 2.4 < distance <= 8. or abs(angle_diff(camera, self.camera)) > 10.:
            return run
        view = image[120:540:8, 240:1060:8]
        self.previous = now, here, camera, view.copy()
        if (not run or prior is None or prior[1] != previous or abs(now - prior[0] - dt) > .001
                or abs(angle_diff(camera, prior[2])) > 6.
                or np.count_nonzero(cv2.absdiff(view, prior[3]).max(axis=2) > 20) < 8):
            return run
        speed = math.dist(previous, here) / dt
        error = abs(angle_diff(bearing(previous, here), bearing(here, self.seed)))
        if (not 5. <= speed <= 16. or not 60. <= error <= 145.
                or crossed(previous, here, self.seed, max_span=18.)
                or not inside_turn(distance, speed, error, dt, FlyMotion.INPUT_LAG)):
            return run
        if (not ui._has_nav_context() or not _flying(ui) or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1.
                or any(ui.nav_gate_at(fix.plane, p) for p in (previous, here, self.seed[:2]))
                or not ui.nav_flight_clear_of_gates(fix.plane, previous, here)
                or not ui.nav_flight_clear_of_gates(fix.plane, here, self.seed[:2])):
            return None
        if self.pid == 10041:
            mesh = getattr(ui.nav_walk(fix.plane), 'mesh', None)
            if (mesh is None or mesh.tags is None or mesh.vertex_y is None
                    or not _clear(ui, mesh, previous, here) or not _clear(ui, mesh, here, self.seed[:2])):
                return run
        logger.info(f'T02 pl={self.pid}: slow retry for seed {self.index+1} at {distance:.1f}m, '
                    f'{speed:.1f}m/s, turn={error:.0f}°')
        return False
