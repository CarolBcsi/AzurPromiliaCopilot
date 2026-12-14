"""PL10105. Check the fold at 13/19 after collecting the western seed first."""
import math
import time
from dataclasses import dataclass

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.chick_airborne import _seed_light
from tasks.explore.minigames.chick_course import BASE, FAR, STACK, WEST
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def west_stack(spec, target, remaining, height, total, collected, rising, same_column, via):
    """Only the verified western detour leaves this exact six-seed layout."""
    if (spec.id != 10105 or spec.type != 5 or spec.plane != 100000 or game_lang() != 'cn'
            or total != 19 or collected != 13 or not rising or not same_column or via
            or height != BASE[2] or target != STACK[1] or spec != minigame_spec(10105)
            or sorted(remaining) != sorted((*STACK[1:], *FAR))):
        return False
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    return len(layout) == len(set(layout)) == 19 and {WEST, *STACK, *FAR}.issubset(layout)


@dataclass(frozen=True)
class WestSpread:
    position: tuple
    camera: float
    lights: tuple
    rock: np.ndarray
    stamp: float


def _leaves(image, spread):
    """Check one complete leaf, its texture and the changing width of its four sections."""
    r, g, b = cv2.split(image[373:493, 548:732].astype(np.int16))
    mask = (g > 136) & (g-r > 27) & (g-b > 64) & (r-b > 25) & (r > 77)
    _, labels, stats, centres = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    large = np.flatnonzero(stats[1:, 4] >= 1200) + 1
    if len(large) != 1:
        return False
    i = large[0]
    x, y, w, h, area = stats[i].tolist()
    cx, cy = centres[i]
    light = g[labels == i]
    if not (9. <= light.std() <= 16. and mask.sum() - area <= 60):
        return False
    bright = np.mean(light > 170)
    top, shoulder, stem, base = np.array_split(labels[y:y+h, x:x+w] == i, 4)
    lean = np.nonzero(base)[1].mean() - np.nonzero(top)[1].mean()
    if spread:
        return (40 <= x <= 66 and 29 <= y <= 37 and 90 <= w <= 114 and 35 <= h <= 46
                and 1810 <= area <= 2550 and .48 <= area/(w*h) <= .61
                and 98 <= cx <= 110 and 48 <= cy <= 55 and .42 <= bright <= .68
                and 300 <= top.sum() <= 550 and 580 <= shoulder.sum() <= 935
                and 525 <= stem.sum() <= 880 and 250 <= base.sum() <= 380 and 2. <= lean <= 25.)
    # 21:35:05. The 50–53 px fold leans to the right in shadow. The
    # earlier turn and the first narrow flutter do not have this profile.
    return (46 <= x <= 58 and 21 <= y <= 28 and 80 <= w <= 96 and 48 <= h <= 55
            and 1450 <= area <= 1740 and .30 <= area/(w*h) <= .40
            and 93 <= cx <= 105 and 44 <= cy <= 50 and .04 <= bright <= .15
            and 280 <= top.sum() <= 450 and 580 <= shoulder.sum() <= 700
            and 300 <= stem.sum() <= 430 and 145 <= base.sum() <= 270 and 35. <= lean <= 49.)


def _view(image, spread):
    if (getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8
            or not _leaves(image, spread)):
        return None
    # The west lamp formerly projected into this lit face of the rock.
    # Reject both a remaining lamp and a featureless dark obstruction.
    side = image[343:446, 761:922]
    ledge = image[482:532, 530:728]
    if (side.max() > 100 or not 27. <= side.mean() <= 45. or side.std() < 3.
            or np.mean(ledge.max(axis=2) < 38) < .98):
        return None
    rock = cv2.cvtColor(image[468:524, 808:902], cv2.COLOR_RGB2GRAY)
    cells = cv2.resize(rock, (3, 3), interpolation=cv2.INTER_AREA).astype(np.int16)
    if not (9. <= rock.std() <= 16. and 31 <= cells[0, 1] <= 45 and 8 <= cells[2, 1] <= 17
            and cells[0, 1] - cells[2, 1] >= 20 and cells[1, 2] - cells[1, 0] >= 9):
        return None
    light = _seed_light(image, True)
    if not light or not (627 <= light[0] <= 644 and 140 <= light[1] <= 167):
        return None
    return light, cells


def _pair(first, second, before, after, spread):
    if game_lang() != 'cn' or not all(
            fix.local and fix.plane == 100000 and fix.position is not None and fix.camera is not None
            and 218. <= fix.camera <= 225. and fix.similarity >= .92 and fix.inlier >= .65
            and math.dist(fix.position, (161.18, -475.33)) <= .18
            and math.dist(fix.position, BASE[:2]) <= .32 for fix in (first, second)):
        return None
    if math.dist(first.position, second.position) > .12 or abs(angle_diff(first.camera, second.camera)) > 3.:
        return None
    a, b = _view(before, spread), _view(after, spread)
    if (not a or not b or np.max(np.abs(a[1]-b[1])) > 5
            or abs(a[0][0]-b[0][0]) > 5 or abs(a[0][1]-b[0][1]) > 13):
        return None
    # The animation and the overhead light both move. A second decode
    # of one scene or activity in the score strip is not enough.
    for ys, xs, minimum in ((slice(373, 493), slice(548, 732), 420),
                            (slice(97, 208), slice(583, 687), 200)):
        change = cv2.absdiff(before[ys, xs], after[ys, xs]).max(axis=2)
        if np.count_nonzero(change > 20) < minimum:
            return None
    return (a[0], b[0]), b[1]


def west_spread(history):
    """Require the last two consecutive spread poses. Never bridge a missing frame."""
    if len(history) < 2:
        return None
    first, before, start = history[-2]
    second, after, end = history[-1]
    if not .12 <= end-start <= 1.4 or not 0. <= time.perf_counter()-end <= .6:
        return None
    pair = _pair(first, second, before, after, True)
    return WestSpread(second.position, second.camera, *pair, end) if pair else None


def west_landed(spread, first, second, before, after):
    if (not isinstance(spread, WestSpread) or not 2.5 <= time.perf_counter() - spread.stamp <= 6.8
            or not all(f.position is not None and f.camera is not None
                       and math.dist(f.position, spread.position) <= .14
                       and abs(angle_diff(f.camera, spread.camera)) <= 5. for f in (first, second))):
        return False
    pair = _pair(first, second, before, after, False)
    if not pair or np.max(np.abs(pair[1] - spread.rock)) > 6:
        return False
    return all(-3 <= x-u <= 11 and abs(y-v) <= 16
               for x, y in pair[0] for u, v in spread.lights)
