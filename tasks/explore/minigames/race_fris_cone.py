"""Read the minimap view cone on its inner rings only, where the outer ring misreads (PL20041, PL20118)."""
import math
from copy import copy
from types import SimpleNamespace

from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.const import MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import angle_diff


def _inner_cone(tracker, image, fix, *, narrow=False):
    """Measure two disjoint rings on one local map alignment. Leave the live tracker untouched."""
    if (not isinstance(tracker, MinimapTracker) or tracker.plane != 101000 or tracker.map is None
            or tracker.result is not fix):
        return None
    reader = copy(tracker)
    # Undo the tracker's pixel-centre offset to reuse its confirmed local fix.
    # A second position search cost up to .25s on the moving first leg.
    u, v = reader.map.world_to_image(*fix.position)
    dx, dy = MINIMAP_CENTER_OFFSET
    x, y = round(u - dx - .5), round(v - dy - .5)
    radius = reader.RADIUS
    chart = reader.map.image
    if not (radius <= x < chart.shape[1] - radius and radius <= y < chart.shape[0] - radius):
        return None
    patch = chart[y-radius:y+radius+1, x-radius:x+radius+1]
    match = SimpleNamespace(crop=reader.get_minimap(image), patch=patch)
    readings = []
    bands = ((14, 24), (25, 33)) if narrow else ((14, 30), (31, 45))
    for band in bands:
        reader.CONE_RADIUS = band
        angle = reader.update_camera(match)
        if angle is None or not math.isfinite(angle):
            return None
        readings.append(reader.map.screen_to_bearing(angle))
    diff = angle_diff(readings[1], readings[0])
    return (readings[0] + diff / 2.) % 360. if abs(diff) <= (1.5 if narrow else 3.) else None
