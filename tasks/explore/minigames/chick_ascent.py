"""Stop a failed PL10106 climb before retrying flight at a different column."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec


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
