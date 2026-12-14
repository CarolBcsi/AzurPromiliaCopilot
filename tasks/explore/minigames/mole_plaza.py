"""PL12055: keep a close empty ring beside the player while waiting for an actual target."""
import math
import time

import cv2
import numpy as np
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


def east_sign_view(fix, camera, tolerance):
    """Two recorded headings at the east edge of the sign, outside the original stance."""
    return (fix.similarity >= .93 and fix.inlier >= .60 and abs(angle_diff(fix.camera, camera)) <= tolerance
            and math.dist(fix.position, (-214.96, -575.66)) <= .10
            and math.dist(fix.position, (-215.57, -575.68)) > .55)


def keep_sign_view(spec, fix, holes, error):
    """Keep PL12055's two front rings in view. This can only veto a camera correction."""
    from tasks.explore.minigames.mole import _project_x

    # 00:08:19–21: three clear readings of 阅读 at 347°. A turn to
    # 359° put sand behind the lock reticle for the next 20 seconds.
    # The same correction must stay suppressed after the countdown.
    if (game_lang() != 'cn' or spec != minigame_spec(12055) or not getattr(fix, 'local', False)
            or getattr(fix, 'plane', None) != spec.plane or fix.position is None or fix.camera is None
            or not (fix.similarity >= .90 and fix.inlier >= .5)
            or not math.dist(fix.position, (-214.98, -575.63)) <= .25
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return False
    # 03:14: a 14.3° residual triggered a turn just before the question
    # appeared. Keep both front holes in view through the empty frames.
    angled = east_sign_view(fix, 351.5, 1.5)
    if not angled and not (16. <= error <= 23. and abs(angle_diff(fix.camera, 347.)) <= 2.):
        return False
    projected = []
    for point in holes:
        distance = math.dist(fix.position, point[:2])
        angle = angle_diff(bearing(fix.position, point), fix.camera)
        if 5.5 <= distance <= 8. and abs(angle) < 30.:
            projected.append((_project_x(distance, angle), distance, angle))
    if len(projected) != 2:
        return False
    left, right = sorted(projected)
    if not (265. <= right[0]-left[0] <= 310. and right[1] + .3 <= left[1] and abs(right[2] - error) < .1):
        return False
    if angled:
        return 480. <= left[0] <= 525. and 765. <= right[0] <= 810.
    return 510. <= left[0] <= 575. and 805. <= right[0] <= 880.


def _side_angle(here, point, holes):
    """Prefer a view that separates the nearest rim from other possible holes and the player."""
    from tasks.explore.minigames.mole import _project_x

    forward = bearing(here, point)
    distance = math.dist(here, point[:2])
    # Keep the rim inside the 30° follow-up cone until the last step.
    angles = (21., 24., 27.) if distance > 2.5 else (24., 27., 30., 33.)
    options = []
    for offset in (*angles, *(-a for a in angles)):
        camera = (forward + offset) % 360.
        x = _project_x(distance, -offset)
        if not 110. <= abs(x - 640.) <= 235.:
            continue
        others = []
        for hole in holes:
            if hole == point:
                continue
            gap = math.dist(here, hole[:2])
            angle = angle_diff(bearing(here, hole), camera)
            if abs(angle) >= 38. or not .8 <= gap <= 16.:
                continue
            u = _project_x(gap, angle)
            if 255 <= u <= 995:
                others.append((u, gap))
        # Near (-214.30,-572.20), centring the near hole puts another
        # one only 54 px away. Turning left instead would leave a 30 px gap.
        if not others:
            continue
        # A hole on the same bearing may be several metres farther away.
        # A scale difference of .55 corresponds to a vertical separation
        # of 61 px in _follow_ring. This only ranks camera angles.
        crowded = [gap for u, gap in others if abs(x - u) < 80.]
        if any(abs(10.4 / (gap + 4.) - 10.4 / (distance + 4.)) <= .55 for gap in crowded):
            continue
        visible = sum(gap <= 8. and abs(u - 640.) >= 85. for u, gap in others)
        if visible:
            options.append((not crowded, visible, len(others), min(abs(x - u) for u, _ in others), camera))
    return max(options)[-1] if options else None


def _stance(ui, spec, fix, holes, staged, steps):
    """Use only the two measured approaches to the same ring. No navigation from the sign alone."""
    if (steps not in (2, 3) or not staged or spec != minigame_spec(12055) or game_lang() != 'cn'
            or getattr(ui, '_mole_sign_read', None) != spec.id or not ui._has_nav_context()
            or not getattr(fix, 'local', False) or fix.plane != spec.plane or fix.position is None
            or fix.camera is None or not all(map(math.isfinite, (*fix.position, fix.camera)))
            or not (fix.similarity >= .68 and fix.inlier >= .42)
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return None
    start, origin, point = staged
    here = fix.position
    if point != (-214.27, -569.38, 138.827) or point not in holes or math.dist(start, spec.pos[:2]) > 2.:
        return None
    gap = math.dist(here, point[:2])
    total = math.dist(start, point[:2]) - gap
    gain = math.dist(origin, point[:2]) - gap
    if (not 1.75 <= gap <= 3.75 or not 2.4 <= total <= 5.85 or math.dist(start, here) > total + .3
            or not (.3 if steps == 3 else 1.1) <= gain <= 2.6 or math.dist(origin, here) > gain + .2
            or any(math.dist(here, other[:2]) < gap + .45 for other in holes if other != point)):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or ui.nav_gate_at(spec.plane, here)
            or not ui.nav_flight_clear_of_gates(spec.plane, here, point[:2])):
        return None
    line = walk.line(here, point[:2])
    if line.water or line.steep or line.is_blocked:
        return None
    for p in (here, *_samples(here, point[:2], .3)):
        y = _floor(mesh, p)
        if y is None or not abs(y - point[2]) <= .8:
            return None
    return point


class PlazaView:
    """Spend at most two of the ordinary camera turns. All inputs here are camera-only."""

    def __init__(self):
        self.previous = None
        self.target = None
        self.turns = 0
        self.last = None
        self.pending = None
        self.sample = None

    def reset_pair(self):
        self.previous = None

    def refreshed(self, fix, image):
        """Do not reuse a pre-turn scene or act until the new cone moves in the requested direction."""
        if self.sample is None:
            return True
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return False
        view = image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(view, self.sample).max(axis=2) > 20) < 8:
            return False
        if self.pending is not None:
            gain = angle_diff(fix.camera, self.last[0]) / self.last[1]
            if not .5 <= gain <= 3. or math.dist(fix.position, self.pending) > .25:
                return False
            self.pending = None
        self.sample = view.copy()
        return True

    def observe(self, ui, spec, fix, holes, staged, steps, stamp, turns):
        """Return True to hold this view instead of immediately recentering on the same hole."""
        from tasks.explore.minigames.mole import _protected

        point = _stance(ui, spec, fix, holes, staged, steps)
        if point is None:
            self.reset_pair()
            return False
        here = fix.position
        if self.pending is not None:
            return True
        if (getattr(ui.device.image, 'shape', None) != (720, 1280, 3) or ui.is_field_locked_on()
                or ui.is_auto_fighting() or ui.is_combo() or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
            self.reset_pair()
            return True
        if self.target is None:
            self.target = _side_angle(here, point, holes)
            if self.target is None:
                self.reset_pair()
                return False
        delta = angle_diff(self.target, fix.camera)
        if (abs(delta) <= 4. or self.turns >= 2 or turns >= 4
                or abs(angle_diff(bearing(here, point), fix.camera)) > 43.):
            self.reset_pair()
            return True
        view = ui.device.image[120:540:8, 240:1060:8]
        previous = self.previous
        self.previous = here, fix.camera, stamp, view.copy()
        if (not previous or math.dist(previous[0], here) > .20 or abs(angle_diff(previous[1], fix.camera)) > 6.
                or not 0. < stamp - previous[2] <= 2.
                or np.count_nonzero(cv2.absdiff(view, previous[3]).max(axis=2) > 20) < 8):
            return True
        gain = 1.7
        if self.last:
            gain = angle_diff(fix.camera, self.last[0]) / self.last[1]
            if not .5 <= gain <= 3.:
                return True
        drag = max(-20., min(20., delta / gain))
        if abs(drag) < 1.5 or _protected(ui) or time.monotonic() - stamp > .55:
            return True
        logger.info(f'T24 pl=12055: view the empty ring from {here}, camera {fix.camera:.1f}, turn {drag:.1f}')
        self.sample = view.copy()
        self.pending = here
        ui.joystick.camera_turn(drag)
        self.last = fix.camera, drag
        self.turns += 1
        self.reset_pair()
        ui._mg_settle(.7)
        return True
