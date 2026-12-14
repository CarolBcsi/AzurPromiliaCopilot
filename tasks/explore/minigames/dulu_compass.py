"""Use the three undisturbed Dulu in the east as bearing references on the five-animal meadow."""
import math
from itertools import permutations

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing

NORTH = (399.78, 1132.6, 241.21)
PEN = (412.609, 1124.34, 241.639)
EAST = ((430.31, 1115.74), (417.35, 1108.61), (427.67, 1107.33))


def meadow_reference(ui, spawn, pen):
    if spawn != NORTH or pen != PEN or game_lang() != 'cn':
        return None
    spec = minigame_spec(20004)
    if not spec or spec.type != 26 or spec.plane != 101000:
        return None
    animals = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    if (len(animals) == 5 and NORTH in animals and all(any(a[:2] == p for a in animals) for p in EAST)
            and [spec.object_world_pos(o) for o in spec.objects_by_tag('trigger')] == [PEN]):
        from tasks.explore.minigames.escort import _herd_count

        if ui._has_nav_context() and _herd_count(ui, 5) == 1:
            return spec
    return None


def east_bearing(markers, fix):
    """Return a heading only for one assignment supported by all three depths and rays."""
    if (len(markers) != 4 or fix.plane != 101000 or not fix.local or fix.position is None
            or not fix.similarity >= .8 or not fix.inlier >= .5 or game_lang() != 'cn'
            or not math.dist(fix.position, NORTH[:2]) <= 16.):
        return None
    near, *far = sorted(markers, key=lambda mark: mark.distance)
    if not 4 <= near.distance <= 14 or not all(22 <= m.distance <= 52 for m in far):
        return None
    for i, marker in enumerate(markers):
        x, y = marker.point
        if (marker.side or not math.hypot((x - 640) / 420, (y - 360) / 205) < .96
                or any(math.dist(marker.point, other.point) < 30. for other in markers[:i])):
            return None
    answers = []
    for order in permutations(EAST):
        angles = []
        for mark, centre in zip(far, order):
            if abs(math.dist(fix.position, centre) - mark.distance) > 1.5:
                break
            ray = math.atan2(mark.point[0] - 640., 600.)
            offset = ray + math.asin(5.25 * math.sin(ray) / mark.distance)
            angles.append((bearing(fix.position, centre) - math.degrees(offset) + 4.) % 360.)
        if len(angles) != 3:
            continue
        deltas = [angle_diff(angle, angles[0]) for angle in angles]
        if max(deltas) - min(deltas) <= 2.5:
            answers.append((angles[0] + sorted(deltas)[1]) % 360.)
    if len(answers) != 1:
        return None
    # 14:54:36 the cone drifted 36.7 degrees while all three
    # distant bearings stayed within 1.3 degrees of one another.
    if fix.camera is not None and not abs(angle_diff(answers[0], fix.camera)) <= 40.:
        return None
    return answers[0]
