"""Settle on a strict entry's stop: the place, the heading, two stable reads."""
import math

from alasio.base.timer import Timer

from tasks.map.resource.resource import angle_diff


def _stable(ui, spec, heading=None):
    """Two local fixes 0.15 m apart, and with `heading` a cone within 6 degrees of it. None if none in 2.5 s."""
    last = None
    for _ in ui.loop(skip_first=False, timeout=Timer(2.5, count=4)):
        fix = ui.minimap.update(ui.device.image, rotation=True)
        if (fix.position is None or fix.plane != spec.plane or not getattr(fix, 'local', True)
                or fix.similarity < .68 or fix.inlier < .42
                or (heading is not None and (fix.camera is None or abs(angle_diff(fix.camera, heading)) > 6.))):
            last = None
            continue
        if last is not None and math.dist(last, fix.position) <= .15:
            return fix.position
        last = fix.position
    return None


def settle_at_stop(ui, spec, stop, *, tolerance, heading=None, safe=None, reach=4., tries=3):
    """
    Stand on `stop` within `tolerance`, facing `heading`, before a strict entry checks its pose.

    The routes land anywhere within their thresholds and walks turn the camera (12-19: 20111 2 m off the stop in
    run 24 and on it facing 330 for 35 in run 26, 12040 1.91 m off after a flight in run 26, 1.2 m and 0.6 m off
    after the marker walks in runs 24/25). Walk onto the stop at walking speed, turn the camera, take two stable
    reads; three times at most.

    Args:
        safe: callable(here) -> bool, the walk to the stop is allowed from here (fences, gates)
        reach: no walk from farther than this

    Returns:
        tuple | None: The settled position, None to refuse
    """
    for _ in range(tries):
        here = ui.minimap.position
        if here is None:
            here = _stable(ui, spec)
            if here is None:
                continue
        gap = math.dist(here, stop)
        if gap > tolerance:
            if gap > reach or (safe is not None and not safe(here)):
                return None
            ui._mg_move_to(spec.plane, (*stop, None), threshold=tolerance * .8, allow_fly=False, speed='walk',
                           timeout=10.)
        if heading is not None:
            ui.camera_set(heading, threshold=4, trials=3)
        settled = _stable(ui, spec, heading)
        if settled is not None and math.dist(settled, stop) <= tolerance:
            return settled
    return None
