"""Estimate PL12035 camera yaw from the measured fan and the front fence at night."""
import math
from statistics import median

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec


def _layout(spec):
    if (getattr(spec, 'id', None) != 12035 or game_lang() != 'cn' or spec.type != 19
            or spec.plane != 100000 or spec != minigame_spec(12035)):
        return None
    starts = spec.objects_by_tag('start')
    rails = spec.objects_by_tag('Rebound0')
    barrels = spec.objects_by_tag('blq')
    if (len(starts) != 1 or len(rails) != 11 or len(barrels) != 10
            or any(o.spawner != 6040750 for o in rails) or any(o.spawner != 6021640 for o in barrels)):
        return None
    start = starts[0]
    rail = min(rails, key=lambda o: math.hypot(o.dx - start.dx, o.dz - start.dz))
    dx, dz = rail.dx - start.dx, rail.dz - start.dz
    depth = math.hypot(dx, dz)
    if not 8.25 < depth < 8.35 or rail.idx != 23:
        return None
    # Ignore the two central faces behind the fence and the innermost
    # pair. They overlap other objects and give misleading headings.
    fan = {}
    for o in barrels:
        x, z = o.dx - start.dx, o.dz - start.dz
        u, v = (x * dz - z * dx) / depth, (x * dx + z * dz) / depth
        if abs(u) >= 4.:
            fan[o.idx] = (u, v, o.dy - start.dy)
    if set(fan) == {31, 30, 4, 6, 28, 29}:
        return depth, fan
    return None


def _rim(image, x, y):
    """Two metallic edges with the dark blue band between them across the same barrel."""
    stripe = image[y-27:y+6, x-6:x+6].astype(np.int16)
    red, green, blue = np.median(stripe, axis=1).T
    for top in range(3, 19):
        for gap in range(4, 11):
            base = top + gap
            trough = top + 1 + np.argmin(green[top+1:base])
            if (green[trough] > 84 or not 16 <= blue[trough] - red[trough] <= 61
                    or min(green[top], green[base]) - green[trough] < 27):
                continue
            dark = stripe[trough, 1:11, 1]
            if np.count_nonzero((stripe[top, 1:11, 1] - dark > 20) & (stripe[base, 1:11, 1] - dark > 20)) >= 6:
                return True
    return False


def _faces(image):
    red, green, blue = cv2.split(image[248:490, 100:1170].astype(np.int16))
    teal = (green - red >= 10) & (green - blue >= -5) & (green > 65) & (green < 167)
    mask = cv2.morphologyEx(teal.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    for (_, _, w, h, area), (x, y) in zip(stats[1:].tolist(), centres[1:].tolist()):
        px, py = round(x) + 100, round(y) + 248
        if (312 <= py <= 402 and 11 <= w <= 85 and 11 <= h <= 70 and 200 < area < 3600
                and .5 <= w / h < 1.8 and _rim(image, px, py)):
            yield px, py, w, h


def _observations(image, fan):
    # The perspective is measured from a camera about 3 m behind the
    # rolling player. Invert x first. Only the matching depth, height
    # and apparent scale can then corroborate that candidate heading.
    for x, y, w, h in _faces(image):
        ray = math.atan2(x - 640., 640.)
        for idx, (u, v, rise) in fan.items():
            correction = math.asin(3. * math.sin(ray) / math.hypot(u, v))
            angle = math.atan2(u, v) - ray - correction
            yaw = math.degrees(angle)
            if abs(yaw) > 49.:
                continue
            depth = u * math.sin(angle) + v * math.cos(angle) + 3.
            if not (175 < w * depth < 800 and 235 < h * depth < 800):
                continue
            # 07:34:41–54: the side faces were 334–395 px down,
            # with a 10 px offset from the upper rim to the emblem.
            projected = 252. + (1460. - 640. * (rise + .2)) / depth
            if abs(y - projected) <= 7.:
                yield yaw, idx, x


def _rail(image, depth, yaw):
    """Verify both rails of the front obstruction at the predicted position and slope."""
    angle = math.radians(yaw)
    sin, cos = math.sin(angle), math.cos(angle)
    distance = depth * cos + 3.
    cx = 640. - 640. * depth * sin / distance
    if not 155. < cx < 1125.:
        return False
    # In a side view the projected fence is no longer horizontal.
    slope = -1470. * sin / (640. * (depth + 3. * cos))
    xs = np.arange(-65, 66) + round(cx)
    ys = np.rint(252. + 1470. / distance + (xs - cx) * slope).astype(int)
    offsets = np.rint(np.arange(-39, 40)[:, None] * (depth + 3.) / distance).astype(int)
    samples = image[ys + offsets, xs].astype(np.int16)
    for left, right in ((0, 40), (45, 86), (91, 131)):
        rows = np.median(samples[:, left:right], axis=1)
        top = 15 + np.argmin(rows[15:30, 1])
        bottom = 47 + np.argmin(rows[47:62, 1])
        inside = rows[33:44].mean(axis=0)
        below = rows[66:76].mean(axis=0)
        if (abs(top - 24) > 4 or abs(bottom - 53) > 4 or not 25 <= bottom - top <= 34
                or inside[1] - max(rows[top, 1], rows[bottom, 1]) < 22
                or below[1] - rows[bottom, 1] < 28 or inside[2] - inside[0] < 42 or below[2] - below[0] < 52):
            return False
    return True


def fan_yaw(spec, image):
    """One optical estimate in degrees clockwise from the start-to-fence bearing, or None.

    Only the caller can verify active controls, scores and consecutive
    independent frames. This function never requests a turn or a roll.
    """
    from tasks.explore.minigames.bowling import _rear_view

    layout = _layout(spec)
    if (not layout or getattr(image, 'shape', None) != (720, 1280, 3)
            or image.dtype != np.uint8 or not _rear_view(image)):
        return None
    depth, fan = layout
    observations = list(_observations(image, fan))
    candidates = []
    for yaw, _, _ in observations:
        cluster = [(a, i, x) for a, i, x in observations if abs(a - yaw) <= .85]
        angles = [a for a, _, _ in cluster]
        xs = sorted(x for _, _, x in cluster)
        if (len(cluster) < 3 or len({i for _, i, _ in cluster}) != len(cluster)
                or max(angles) - min(angles) > 1.2 or xs[-1] - xs[0] < 180
                or any(b - a < 65 for a, b in zip(xs, xs[1:]))):
            continue
        candidates.append((len(cluster), median(angles)))
    if not candidates or max(a for _, a in candidates) - min(a for _, a in candidates) > 1.2:
        return None
    _, yaw = max(candidates)
    return yaw if _rail(image, depth, yaw) else None


# 07:34:32–40: three successive rear views before the front rail
# became visible. 11:43 started on the same first view in daylight.
# Each pair describes separate sections of the glowing boundary.
_APPROACH = (
    ((360, 520, 0., 484), (900, 1060, 0., 456)),
    ((400, 600, -.39, 450), (660, 960, .08, 420)),
    ((300, 580, -.12, 425), (720, 900, .49, 482)),
)


def _boundary(image, x0, x1, slope, centre):
    """Verify a continuous glow with a crest between two less blue edges."""
    xs = np.arange(x0, x1)
    ys = np.rint(centre + (xs - (x0 + x1) / 2.) * slope).astype(int)
    strip = image[ys + np.arange(-60, 61)[:, None], xs]
    r, g, b = cv2.split(strip.astype(np.int16))
    luma = cv2.cvtColor(strip, cv2.COLOR_RGB2GRAY)
    bands = (slice(9, 24), slice(55, 74), slice(99, 114))
    high, mid, low = (np.median((b - r)[band], axis=0) for band in bands)
    support = (mid > 88) & (mid - high > 13) & (mid - low > 23)
    if support.mean() < .52 or min(chunk.mean() for chunk in np.array_split(support, 3)) < .18:
        return False
    up, crest, down = (float(np.median(luma[band])) for band in bands)
    if crest - min(up, down) < 9 or np.median(mid) - np.median(low) < 32:
        return False
    # A bright sky or a flat blue panel lacks a narrow ridge with
    # the measured slope along the segment.
    cyan = (b > 130) & (g > 84) & (b - r > 56) & (b - g > 17)
    counts = cyan.reshape(121, -1, 20).sum(axis=2)
    rows = np.argmax(counts.cumsum(axis=0) >= .5 * counts.sum(axis=0), axis=0)
    return np.count_nonzero((counts.sum(axis=0) >= 180) & (abs(rows - 60) <= 16)) >= .75 * len(rows)


def opening_view(spec, image):
    """Return a search stage only, never a camera yaw or a launch decision."""
    from tasks.explore.minigames.bowling import _rear_view

    if (_layout(spec) is None or getattr(image, 'shape', None) != (720, 1280, 3)
            or image.dtype != np.uint8 or not _rear_view(image)):
        return None
    # The sloping boundary is shared by other boards. In these three
    # views the ground below the left edge is a muted blue (median
    # blue minus red 48–66). PL20095 has grass here instead.
    floor = image[524:561, 380:545].astype(np.int16)
    blue = floor[:, :, 2] - floor[:, :, 0]
    if not 46 <= np.median(blue) <= 72 or np.mean(blue >= 42) < .58 or np.mean(blue > 85) > .06:
        return None
    stages = [i for i, segments in enumerate(_APPROACH)
              if all(_boundary(image, *segment) for segment in segments)]
    return stages[0] if len(stages) == 1 else None
