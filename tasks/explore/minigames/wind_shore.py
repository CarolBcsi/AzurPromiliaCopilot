"""PL20219: check the shoreline marker and reach the second flower by the northern ramp."""
import math
import time
from copy import copy
from dataclasses import replace

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames import wind_melody as melody
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.wind_chime import _sprite_badge, flowers
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.target import select_targets

START = (-472.29, -256.33, 222.73)
FIRST = (-463.04, -258.66, 222.531)
SECOND = (-449.533, -253.938, 226.164)
THIRD = (-433., -250.18, 223.413)
CHEST = (-381.22, -192.44, 224.547)
OTHER_CHEST = (-487.092, -272.149)
# The 226.18m flower is on rock 38961, over a gap in the mesh.
# From the north a dry point .64m from the flower is on the same rock.
RAMP = ((-452., -245.9), (-446.5, -245.4), (-446.3, -251.2), (-448.92, -253.74))
EXIT = ((-434.4, -248.9), (-433.03, -249.68))


def shore_badge(image):
    """Recognise the low tent behind the investigation row, never the nearby chest disc."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    r, g, b = cv2.split(image[310:452, 805:987])
    red = (r > 141) & (cv2.subtract(r, g) > 47) & (cv2.subtract(r, b) > 44)
    white = cv2.min(cv2.min(r, g), b) > 180
    # 21:57:53–57: full tent at (901,381), then three disjoint
    # red folds below the overlaid row at (901,388).
    mask = red.astype(np.uint8)
    parts = [row for row in cv2.connectedComponentsWithStats(mask)[2][1:].tolist() if row[-1] >= 75]
    if len(parts) == 1:
        x, y, w, h, area = parts[0]
        if not (52 <= w <= 67 and 45 <= h <= 55 and 900 <= area <= 1340):
            return False
    elif len(parts) == 3:
        left, middle, right = sorted(parts)
        if not (12 <= left[2] <= 20 and 13 <= left[3] <= 22 and 86 <= left[4] <= 149
                and 13 <= middle[2] <= 21 and 15 <= middle[3] <= 25 and 135 <= middle[4] <= 205
                and 27 <= right[2] <= 37 and 31 <= right[3] <= 44 and 325 <= right[4] <= 450
                and 16 <= left[1]-right[1] <= 24 and 9 <= middle[0]-left[0] <= 19):
            return False
        x, y = left[0], right[1]
        w, h = right[0]+right[2]-x, right[3]
    else:
        return False
    cx, cy = x+w//2, y+h//2
    if not (85 <= cx <= 107 and 53 <= cy <= 82):
        return False
    region = np.s_[cy-36:cy+36, cx-38:cx+38]
    return bool(610 <= red[region].sum() <= 1380 and 1120 <= white[region].sum() <= 3420)


def fading_first(image, fix, expected, last):
    """Confirm a single full column with its fading light beside the first shoreline plant."""
    if (last is None or not last[0].local or not fix.local or last[0].plane != 101000 or fix.plane != 101000
            or not 583 <= expected <= 594 or not 593 <= last[1][0] <= 606 or not 312 <= last[1][1] <= 333
            or math.dist(fix.position, (-473.26, -255.89)) > .24
            or math.dist(last[0].position, fix.position) > .16 or abs(angle_diff(fix.camera, 115.)) > 3.
            or abs(angle_diff(last[0].camera, fix.camera)) > 3.
            or getattr(image, 'shape', None) != (720, 1280, 3)):
        return None
    # 00:53:30. The beam at x=598 dimmed on the second view.
    # Its base was still lit and the two yellow points moved down together.
    blue = image[154:266, 584:610].astype(np.int16)
    excess = blue[:, :, 2] - blue[:, :, 1]
    means = excess.mean(axis=0)
    column = int(np.argmax(means))
    if (not 10 <= column <= 18 or not 23 <= means[column] <= 36
            or abs(584+column-last[1][0]) > 5):
        return None
    profile = excess[:, column-2:column+3].mean(axis=1)
    if (not 72 <= np.count_nonzero(profile > 18) <= 100
            or not 13 <= np.count_nonzero(profile > 33) <= 35):
        return None
    r, g, b = cv2.split(image[252:307, 552:604].astype(np.int16))
    lights = (r > 174) & (g > 203) & (b < 170) & (g-b > 56) & (r-b > 36)
    blobs = [(x, y, w, h, area) for x, y, w, h, area in
             cv2.connectedComponentsWithStats(lights.astype(np.uint8))[2][1:].tolist() if area >= 8]
    if len(blobs) != 2:
        return None
    left, right = sorted(blobs)
    if (not 15 <= left[0] <= 22 or not 8 <= right[0]-left[0] <= 15 or abs(left[1]-right[1]) > 3
            or not all(23 <= y <= 43 and 4 <= w <= 11 and 5 <= h <= 12 and 18 <= n <= 63
                       for _, y, w, h, n in blobs)):
        return None
    r, g, b = cv2.split(image[283:332, 561:609].astype(np.int16))
    if not 490 <= np.count_nonzero((g-r > 30) & (g-b > 10) & (g > 80)) <= 900:
        return None
    return 584 + column, 324, True


def _shore_camera(tracker, image, fix):
    """A bright stream flipped the outer cone by 155 degrees. Refit two inner bands in place."""
    if not isinstance(tracker, MinimapTracker):
        return fix.camera
    if (fix.plane != 101000 or not fix.local or fix.position is None or tracker.map is None
            or not (fix.similarity >= .85 and fix.inlier >= .5)):
        return None
    crop = np.ascontiguousarray(tracker.get_minimap(image))
    match = tracker._locate(crop, tracker.get_mask(crop), fix.position, 0.)
    if (not match or match.border or match.similarity < .85 or match.inlier < .5
            or math.dist(match.position, fix.position) > .15):
        return None
    reader = copy(tracker)
    angles = []
    for band in ((14, 25), (26, 36)):
        reader.CONE_RADIUS = band
        screen = reader.update_camera(match)
        if screen is None or not math.isfinite(screen):
            return None
        angles.append(reader.map.screen_to_bearing(screen))
    delta = angle_diff(*angles)
    if abs(delta) > 7.:
        return None
    return (angles[1] + .5*delta) % 360.


def _shore_lane(ui, walk, a, b, hazards):
    if not math.dist(a, b) <= 18. or not melody._lane(ui, minigame_spec(20219), walk, a, b):
        return False
    levels = []
    for p in (a, *_samples(a, b, .18)):
        y = melody._surface(walk.mesh, p, 20219)
        if (y is None or not 222.5 <= y <= 226.95 or (levels and abs(y-levels[-1]) > .35)
                or ui.nav_gate_at(101000, p) or any(math.dist(p, q) < 4. for q in hazards)):
            return False
        levels.append(y)
    route = walk.mesh.route(a, b, heights=(levels[0], levels[-1]), radius=.1)
    return route.status == 'mesh' and route.points == [b] and not hasattr(route.points[0], 'kind')


class ShoreMelody(melody.Melody):
    def _has_badge(self, image):
        return _sprite_badge(image) or shore_badge(image)

    def _camera(self, image, fix):
        if math.dist(fix.position, START[:2]) > 12. or not isinstance(self.ui.minimap, MinimapTracker):
            return fix
        camera = _shore_camera(self.ui.minimap, image, fix)
        if camera is None:
            return None
        return replace(fix, camera=camera)

    def _approach(self, fix, point):
        if point not in (SECOND, THIRD):
            return super()._approach(fix, point)
        start, route = (FIRST, RAMP) if point == SECOND else (SECOND, EXIT)
        if math.dist(fix.position, start[:2]) > .95:
            return None
        goals = list(route)
        actors = select_targets(101000, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
        hazards = [o.position for o in actors if math.dist(o.position, SECOND[:2]) < 27.]
        if not all(_shore_lane(self.ui, self.walk, a, b, hazards) for a, b in zip([fix.position, *goals], goals)):
            return None
        for _ in range(32):
            p, goal = fix.position, goals[0]
            gap = math.dist(p, goal)
            if gap <= .35:
                goals.pop(0)
                if not goals:
                    y = melody._surface(self.walk.mesh, p, self.spec.id)
                    return fix if y is not None and abs(y-point[2]) <= 1.25 and math.dist(p, point[:2]) <= .95 else None
                continue
            if not _shore_lane(self.ui, self.walk, p, goal, hazards) or time.monotonic() >= self.deadline:
                return None
            travel = min(1.6, gap-.2)
            heading = angle_diff(bearing(p, goal), fix.camera + GotoController.CONE_OFFSET)
            melody.walk_pulse(self.ui.device, heading, round(1000*travel/MotionModel.WALK_SPEED))
            fresh = self._settled(p, travel*1.45+.3)
            if (not fresh or math.dist(fresh.position, goal) > gap-.12
                    or not _shore_lane(self.ui, self.walk, p, fresh.position, hazards)):
                return None
            fix = fresh
            self.ui.nav_height_track(fix.position)
        return None

    def _chest(self, anchor):
        # The 21–22m box was already visible before investigation.
        if math.dist(anchor, self.path[-1][:2]) > .95 or math.dist(anchor, OTHER_CHEST) < 80.:
            return False
        return super()._chest(anchor)


def prepare_shore(ui, spec, start, origin, path):
    """Preserve the exact row, original marker and independent light and chest checks."""
    if (game_lang() != 'cn' or spec != minigame_spec(20219) or start != spec.pos or start != START
            or not path or len(path) != 14 or path != flowers(spec) or tuple(path[:3]) != (FIRST, SECOND, THIRD)
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('qikbo')] != [START]
            or [spec.object_world_pos(o) for o in spec.objects_by_spawner(50030)] != [CHEST]
            or origin is None or not math.dist(origin, START[:2]) <= 2.5):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    h = melody._surface(mesh, origin, spec.id)
    if h is None or not abs(h-start[2]) <= 1.25 or not melody._lane(ui, spec, walk, origin, FIRST[:2]):
        return None
    run = ShoreMelody(ui, spec, walk, path)
    return run if run.investigate(origin) else None
