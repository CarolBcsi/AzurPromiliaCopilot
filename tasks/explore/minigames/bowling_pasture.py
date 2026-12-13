"""Fit the opening six-barrel formation on PL20203 before aiming down an outside column."""
import math
from itertools import combinations

from tasks.explore.minigames.data import minigame_spec


def _layout(spec):
    """Each triangle has two outside barrels and a recessed barrel nearer the centre."""
    starts = spec.objects_by_tag('start')
    barrels = spec.objects_by_tag('blq')
    if spec.id != 20203 or len(starts) != 1 or len(barrels) != 6:
        return ()
    start = starts[0]
    points = []
    for item in barrels:
        x, z = item.dx - start.dx, item.dz - start.dz
        points.append((math.hypot(x, z), math.degrees(math.atan2(x, z)) % 360.))
    points.sort()
    centre = (points[0][1] + points[1][1]) / 2.
    layout = [(d, a - centre) for d, a in points]
    for side in (-1, 1):
        group = [(d, side * a) for d, a in layout if side * a > 0.]
        if (len(group) != 3 or not (12. < group[0][0] < 12.3 and 8. < group[0][1] < 9.5)
                or not (13. < group[1][0] < 13.3 and 4. < group[1][1] < 5.)
                or not (14. < group[2][0] < 14.6 and 7. < group[2][1] < 8.)):
            return ()
    return layout


def _pose(layout, hits):
    """Require three different rims in both groups, all explaining one camera heading."""
    if not layout or not 3 <= len(hits) <= 8:
        return None
    candidates = []
    for x, y, score in hits:
        # Same focal length and camera setback as bowling._lane_angle.
        ray = math.atan2(x - 640., 640.)
        for distance, bearing in layout:
            angle = ray + math.asin(3. * math.sin(ray) / distance)
            yaw = bearing - math.degrees(angle)
            # At 18:27:16 the three depths put the rim at y=328,322,317.
            height = 222. + 1610. / (3. + distance * math.cos(angle))
            if abs(yaw) <= 36. and abs(height - y) <= 5.:
                candidates.append((yaw, x, y, score, bearing))
    evidence = {}
    for triple in combinations(candidates, 3):
        angles, xs, ys, scores, bearings = zip(*triple)
        if (max(angles) - min(angles) > .8 or len(set(xs)) != 3 or len(set(bearings)) != 3
                or not min(bearings) < 0. < max(bearings)):
            continue
        # Keep the original paired-rim colour and spacing checks.
        if not any(93 <= abs(xs[i] - xs[j]) <= 180 and abs(ys[i] - ys[j]) <= 15
                   and max(scores[i], scores[j]) >= .80 for i, j in combinations(range(3), 2)):
            continue
        for yaw, x, _, _, bearing in triple:
            if bearing in evidence and evidence[bearing][0] != x:
                return None
            evidence[bearing] = x, yaw
    if not evidence:
        return None
    columns, angles = zip(*evidence.values())
    if len(set(columns)) != len(columns) or max(angles) - min(angles) > .8:
        return None
    return sum(angles) / len(angles), tuple(evidence)


class PastureAim:
    """Once the triangles are visible, never fall back to their nearest inner barrel."""

    def __init__(self):
        self.layout = _layout(minigame_spec(20203))
        self.target = None
        self.sample = None
        self.tracking = False

    def observe(self, image, correction=None):
        from tasks.explore.minigames.bowling import _night_hits

        hits = _night_hits(image, 20203)
        if self.layout and len(hits) >= 3:
            self.tracking = True
        pose = _pose(self.layout, hits)
        if pose is None:
            return None
        yaw, bearings = pose
        sample = image[230:560:5, 40:1160:5].tobytes()
        if sample == self.sample:
            return None
        self.sample = sample
        if self.target is None:
            # Require a measured outside rim on the chosen side. At 18:27
            # x=665 belonged to the inside barrel, despite being nearest to 640.
            sides = {math.copysign(1., a) for a in bearings if abs(a) > 7.}
            axes = [sum(a for _, a in self.layout if side * a > 7.) / 2. for side in sides]
            self.target = min(axes, key=lambda a: abs(a - yaw))
        if not any(a * self.target > 0. and abs(a) > 7. for a in bearings):
            return None
        distance = min(d for d, a in self.layout if a * self.target > 0.)
        if correction:
            # Grass animation makes frames fresh even while the old view is still buffered.
            previous, _, _, requested = correction
            gain = (previous - (self.target - yaw)) / requested
            if not .45 <= gain <= 2.8:
                return None
        direction = math.radians(self.target - yaw)
        depth = 3. + distance * math.cos(direction)
        x = round(640. + 640. * distance * math.sin(direction) / depth)
        return x, round(222. + 1610. / depth) + 14, 11.2 / (distance + 3.)
