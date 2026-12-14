"""A dim shaft above the third PL10114 flower, distinct from the glowing notes in the foreground."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def dusk_flower(spec, fix, image, expected):
    """22:20:58: projected x738. The 162-blue threshold kept just 25 rows at x727."""
    if (game_lang() != 'cn' or spec.id != 10114 or spec != minigame_spec(10114)
            or getattr(image, 'shape', None) != (720, 1280, 3) or fix.camera is None
            or not 245. <= fix.camera <= 266. or not 672. <= expected <= 812.
            or not math.dist(fix.position, (3.89, 724.92)) <= .55):
        return None
    r, g, b = cv2.split(image[55:346, 310:970].astype(np.int16))
    blue = (b >= 124) & (b-r >= 38) & (b-g >= 17) & (g-r >= 6)
    contrast = b[:, 16:-16] - np.maximum(b[:, :-32], b[:, 32:]) >= 24
    core = (blue[:, 16:-16] & contrast).astype(np.uint8)
    votes = cv2.boxFilter(core, cv2.CV_32F, (3, 54), normalize=False, borderType=cv2.BORDER_CONSTANT)
    beams = [(x+326+w//2, y+55+h) for x, y, w, h, area in
             cv2.connectedComponentsWithStats((votes >= 112).astype(np.uint8))[2][1:].tolist()
             if 3 <= w <= 19 and 60 <= h <= 139 and h >= 4*w and 215 <= area <= 1450]
    if len(beams) != 1:
        return None
    x, y = beams[0]
    if not 210 <= y <= 260 or abs(x-expected) > 24.:
        return None
    patch = image[y-14:y+46, x-30:x+30]
    r, g, b = cv2.split(patch.astype(np.int16))
    gold = (r > 140) & (g > 185) & (g-b > 35) & (g-r > 3)
    sparkle = (g > 207) & (b > 210) & (r > 162)
    leaf = (g-r > 25) & (g-b >= -12) & (g >= 95)
    if not (8 <= gold.sum() <= 240 and 15 <= sparkle.sum() <= 330 and leaf.sum() >= 350):
        return None
    return x, y, patch.copy()


def follows(previous, now, fix, beam):
    if not previous or not beam:
        return False
    stamp, prior, other = previous
    return (.14 <= now-stamp <= 1.65 and math.dist(prior.position, fix.position) <= .2
            and abs(angle_diff(prior.camera, fix.camera)) <= 4.
            and math.dist(beam[:2], other[:2]) <= 10.
            and np.count_nonzero(cv2.absdiff(beam[2], other[2]).max(axis=2) > 24) >= 60)


def long_step(ui, spec, walk, start, end):
    """Use a longer walk only with dry clearance on both sides and room to coast."""
    from tasks.explore.minigames.cage_route import _floor, _samples
    from tasks.map.route.target import select_targets

    distance = math.dist(start, end)
    if not 5. <= distance <= 10.5:
        return False
    dx, dz = (end[0]-start[0])/distance, (end[1]-start[1])/distance
    floor = _floor(walk.mesh, start)
    tracked = ui.nav_height_here(start)
    if floor is None or tracked is None or not abs(floor-tracked) <= .55:
        return False
    targets = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(obj.position, start) < 9. for obj in targets):
        return False
    for offset in (-.6, 0., .6):
        a = start[0]+offset*dz, start[1]-offset*dx
        b = a[0]+4.4*dx, a[1]+4.4*dz
        line = walk.line(a, b)
        if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, a, b):
            return False
        last = floor
        for p in (a, *_samples(a, b, .25)):
            height = _floor(walk.mesh, p)
            if (height is None or abs(height-last) > .25 or abs(height-floor) > 1.
                    or ui.nav_gate_at(spec.plane, p)):
                return False
            last = height
        plan = walk.mesh.route(a, b, heights=(floor, last), radius=.15)
        if plan.status != 'mesh' or plan.points != [b]:
            return False
    return True
