"""Decide whether another lift can reach the seeds on the next level."""
import math
from dataclasses import dataclass

import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff
from tasks.map.route.navmesh import WATER_TAG


@dataclass(frozen=True)
class RidgeColumn:
    """Two possible floors. The required rises are measured from the upper one only."""
    upper: float
    lower: float
    middle_rise: float
    top_rise: float


def _ridge_layers(mesh, point):
    """Return all dry layers. Do not silently select the nearest floor."""
    layers = []
    for tri in mesh.candidates(point):
        if not mesh.contains(tri, point):
            continue
        y = float(mesh.height(tri, point))
        if mesh.tags[tri] == WATER_TAG or not math.isfinite(y):
            return None
        layers.append(y)
    if not layers:
        return None
    return sorted(layers)


def ridge_column(spec, seeds, dest, height, total, mesh, before, after):
    """Geometry only for the second 11027 stack after 7/18. No altitude or input decision.

    before and after are horizontal fixes. The 10:06 landing projected
    onto two stacked triangles and a two-dimensional fix cannot tell
    which one supported the player. A later visual check must do that.
    """
    if (spec.id != 11027 or spec.plane != 100000 or spec.type != 5 or game_lang() != 'cn'
            or total != 18 or len(seeds) != 11 or spec != minigame_spec(11027)
            or mesh is None or mesh.tags is None or mesh.vertex_y is None):
        return None
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    if len(layout) != total or len(set(layout)) != total:
        return None
    column = (-81.162, -452.028)
    stack = sorted(p[2] for p in layout if p[:2] == column)
    if (stack != [129.525, 132.005, 134.305] or height != stack[0] or dest != (*column, stack[1])
            or sorted(seeds) != sorted(p for i, p in enumerate(layout) if i not in (10, 17, 4, 1, 2, 3, 7))):
        return None
    if (any(p is None or len(p) != 2 or not all(map(math.isfinite, p)) or math.dist(p, column) > .35
            for p in (before, after)) or math.dist(before, after) > .15):
        return None
    for p in (column, before, after):
        levels = _ridge_layers(mesh, p)
        if not levels or len(levels) != 2:
            return None
        low, high = levels
        if not (126.6 <= low <= 126.95 and .55 <= height - high <= .95 and 1.8 <= high - low <= 2.2):
            return None
        # At (-81.15, -452.28) the upper shelf ends within .20 m.
        # Require the small stationary footprint, never a walking lane.
        for i in range(24):
            angle = math.tau * i / 24
            rim = p[0] + .18 * math.sin(angle), p[1] + .18 * math.cos(angle)
            levels = _ridge_layers(mesh, rim)
            if (not levels or abs(levels[-1] - high) > .15
                    or any(min(abs(y - high), abs(y - low)) > .15 for y in levels)):
                return None
    return RidgeColumn(high, low, stack[1] - high, stack[2] - high)


def _ledge_pair(first, second, before, after, state, *, takeoff_camera=None):
    from tasks.explore.minigames.chick_airborne import air_state, left_still, oblique_still

    # 09:15:59: the flight button remains visible both in flight and on foot.
    # Compare independent pictures while stopped just below the next two seeds.
    column = (161.336, -475.379)
    if not all(fix.camera is not None and math.dist(fix.position, column) <= .55 for fix in (first, second)):
        return False
    if not all(isinstance(im, np.ndarray) and im.shape == (720, 1280, 3) for im in (before, after)):
        return False
    change = np.abs(before[348:505, 531:741].astype(np.int16) - after[348:505, 531:741])
    if np.count_nonzero(change.max(axis=2) > 15) < 24 or not air_state(before) == air_state(after) == state:
        return False
    left = left_still(before, after)
    if left is not None:
        return (left and all(222. <= fix.camera <= 227. for fix in (first, second))
                and abs(angle_diff(first.camera, second.camera)) <= 2.
                and (takeoff_camera is None or all(abs(angle_diff(fix.camera, takeoff_camera)) <= 3.
                                                   for fix in (first, second))))
    if all(abs(angle_diff(fix.camera, 219.)) <= 6.
           and (takeoff_camera is None or abs(angle_diff(fix.camera, takeoff_camera)) <= 3.)
           for fix in (first, second)):
        return True
    # At 12:35:15–17 the cone alternated between 211.6° and 216.7°.
    # Both lights moved at most two pixels. Verify those landmarks in
    # both frames before allowing this separate camera observation.
    return (all(210. <= fix.camera <= 218.
                and (takeoff_camera is None or abs(angle_diff(fix.camera, takeoff_camera)) <= 5.5)
                for fix in (first, second)) and oblique_still(before, after))


def ledge_view(first, second, before, after):
    from tasks.explore.minigames.chick_bright import bright_view

    if _ledge_pair(first, second, before, after, 'airborne'):
        return second.position, second.camera, after.copy()
    return bright_view(first, second, before, after)


def spread_above_ledge(history):
    """Bridge exactly one spin frame between two verified spread views. No contact while sampling."""
    from tasks.explore.minigames.chick_airborne import air_state, shade_lights

    if len(history) != 3:
        return None
    (first, before, start), (_, turn, middle), (last, after, end) = history
    if (not start < middle < end or not .4 <= end - start <= 1.65
            or not all(f.camera is not None and 218. <= f.camera <= 222.
                       and math.dist(f.position, (161.336, -475.379)) <= .28
                       and math.dist(f.position, last.position) <= .15 for f, _, _ in history)
            or air_state(turn, include_turn=True) != 'turning'):
        return None
    views = [shade_lights(image) for image in (before, turn, after)]
    if not all(views):
        return None
    for light in zip(*views):
        if np.ptp([p[0] for p in light]) > 6. or np.ptp([p[1] for p in light]) > 16.:
            return None
    return ledge_view(first, last, before, after)


def landed_on_ledge(takeoff, first, second, before, after):
    from tasks.explore.minigames.chick_airborne import same_height
    from tasks.explore.minigames.chick_bright import BrightSpread, bright_landing

    if isinstance(takeoff, BrightSpread):
        return bright_landing(takeoff, first, second, before, after)

    pos, camera, air = takeoff
    return (all(math.dist(fix.position, pos) <= .35 for fix in (first, second))
            and _ledge_pair(first, second, before, after, 'grounded', takeoff_camera=camera)
            and same_height(air, before) and same_height(air, after))


def would_repeat_unverified_lift(spec, seeds, dest, height, total):
    """Call only after an unsuccessful attempt with no verified score increase."""
    if (spec.id != 10106 or spec.type != 5 or spec.plane != 100000 or game_lang() != 'cn'
            or total != 19 or len(seeds) != 13 or spec != minigame_spec(10106)):
        return False
    pads = spec.objects_by_tag('mushroom')
    if len(pads) != 1 or pads[0].spawner != 8001400:
        return False
    pad = spec.object_world_pos(pads[0])
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    if len(set(layout)) != total or sorted(seeds) != sorted(layout[6:]):
        return False
    # 09:23:36: 6/19 by the mushroom. Its seed is .95 m off the
    # mushroom centre. Neither that count nor the persistent flight
    # icon proves the chick transferred to the 171 m platform.
    last = layout[5]
    if (height != last[2] or math.dist(last, (-319.316, 4.934, 164.265)) > .05
            or not .9 < math.dist(last[:2], pad[:2]) < 1. or not 1.1 < height - pad[2] < 1.3):
        return False
    # A true same-column lift earned 1 -> 3. Four different columns
    # without any increase on the high approach only flipped flight.
    # Do not suppress a later same-column climb after a real pickup.
    return (dest in layout[6:9] and not any(p[:2] == dest[:2] for p in layout[:6])
            and 6.7 <= dest[2] - height <= 7.6)
