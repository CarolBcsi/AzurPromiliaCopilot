"""Verify the second ground pickup on PL11027 after two readings of 2/18."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff

_FIRST = (-83.733, -469.287, 120.232)
_SECOND = (-80.577, -465.77, 121.425)


def _isolated_stride(origin, end, duration, remaining):
    """Test the finite segment against every pending column, including the ones overhead."""
    dx, dz = end[0] - origin[0], end[1] - origin[1]
    span = math.hypot(dx, dz)
    if not (2.3 <= span <= 6.8 and 2.4 <= span / duration <= 6.5 and math.dist(end, _SECOND[:2]) <= 2.5):
        return False
    for seed in remaining:
        x, z = seed[0] - origin[0], seed[1] - origin[1]
        t = (x * dx + z * dz) / (span * span)
        if seed == _SECOND:
            # At 10:06 the chick passed within .59 m. At 12:38 it cut
            # across the edge at 2.17 m, coasting to a stop 2.41 m away.
            if not (.1 <= t <= .95 and math.hypot(x - t * dx, z - t * dz) <= 2.3):
                return False
        else:
            t = max(0., min(1., t))
            if math.hypot(x - t * dx, z - t * dz) <= 3.2:
                return False
    return True


def second_seed(spec, target, remaining, origin, duration, prior, current):
    """Only for two stable 2/18 readings after walking from the first confirmed ground seed."""
    if (spec.id != 11027 or spec.plane != 100000 or spec.type != 5 or game_lang() != 'cn'
            or spec != minigame_spec(11027) or target != _SECOND or len(remaining) != 17
            or not .5 <= duration <= 1.15 or origin is None or len(origin) != 2
            or not math.dist(origin, _FIRST[:2]) <= 2.8 or not 3.2 <= math.dist(origin, target[:2]) <= 5.5):
        return False
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    if (len(layout) != 18 or len(set(layout)) != 18 or _FIRST not in layout or target not in layout
            or sorted(remaining) != sorted(p for p in layout if p != _FIRST)):
        return False
    for fix in (prior, current):
        if (not fix.local or fix.plane != spec.plane or not (fix.similarity >= .86 and fix.inlier >= .60)
                or fix.position is None or len(fix.position) != 2 or fix.camera is None or not math.isfinite(fix.camera)
                or not _isolated_stride(origin, fix.position, duration, remaining)):
            return False
    return (math.dist(prior.position, current.position) <= .3
            and abs(angle_diff(prior.camera, current.camera)) <= 6.)
