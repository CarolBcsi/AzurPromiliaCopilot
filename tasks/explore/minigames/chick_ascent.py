"""Decide whether another lift can reach the seeds on the next level."""
import math

import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def _ledge_pair(first, second, before, after, state):
    from tasks.explore.minigames.chick_airborne import air_state

    # 09:15:59: the flight button remains visible both in flight and on foot.
    # Compare independent pictures while stopped just below the next two seeds.
    column = (161.336, -475.379)
    if not all(fix.camera is not None and math.dist(fix.position, column) <= .55
               and abs(angle_diff(fix.camera, 219.)) <= 6. for fix in (first, second)):
        return False
    if not all(isinstance(im, np.ndarray) and im.shape == (720, 1280, 3) for im in (before, after)):
        return False
    change = np.abs(before[348:505, 531:741].astype(np.int16) - after[348:505, 531:741])
    return (np.count_nonzero(change.max(axis=2) > 15) >= 24
            and air_state(before) == air_state(after) == state)


def ledge_view(first, second, before, after):
    if _ledge_pair(first, second, before, after, 'airborne'):
        return second.position, second.camera, after.copy()
    return None


def landed_on_ledge(takeoff, first, second, before, after):
    from tasks.explore.minigames.chick_airborne import same_height

    pos, camera, air = takeoff
    return (all(fix.camera is not None and abs(angle_diff(fix.camera, camera)) <= 3.
                and math.dist(fix.position, pos) <= .35 for fix in (first, second))
            and _ledge_pair(first, second, before, after, 'grounded')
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
