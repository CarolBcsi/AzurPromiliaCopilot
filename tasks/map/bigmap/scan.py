"""
Read what the big map shows of a whole plane: the markers of tasks/map/bigmap/markers.py, view after view.

    class Eggs(BigmapScan):
        def run(self):
            for marker in self.bigmap_scan(MapPlane.find(100000), kinds=[MapMarkerType.find(91)]):
                print(marker.kind, marker.position)

The views step over the regions of the plane (MapRegion polygons) at the opening zoom, a view under the fog of
war shows only the static markers that lie in it. A marker seen in two views is one.
"""
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.map.bigmap.asset import BIGMAP_DETAIL_CHECK
from tasks.map.bigmap.bigmap import BigMap
from tasks.map.bigmap.markers import MarkerFinder, merge_markers
from tasks.map.bigmap.view import SCREEN_CENTRE
from tasks.map.keywords import MapMarkerType, MapRegion

# Metres between two views: the map on screen at the opening zoom less a margin, 2.1215 px/m on 新芽山谷
SCAN_STEP = (460, 250)
# A marker list that stays the same this long is complete, markers far from the player are drawn late
SETTLE_SECONDS = 1.5


def scan_points(plane, step=SCAN_STEP):
    """
    Centres of the views that cover the regions of a plane, in rows from north to south.

    Returns:
        list[tuple[float, float]]: World (x, z)
    """
    polygons = [np.array(r.polygon) for r in MapRegion.instances.values() if r.plane_id == plane.id]
    if not polygons:
        return []
    points = np.vstack(polygons)
    x1, z1 = points.min(axis=0)
    x2, z2 = points.max(axis=0)
    xs = np.arange(x1 + step[0] / 2, x2 + step[0] / 2, step[0])
    zs = np.arange(z2 - step[1] / 2, z1 - step[1] / 2, -step[1])
    out = []
    for row, z in enumerate(zs):
        # Back and forth, the shortest drags
        for x in (xs if row % 2 == 0 else xs[::-1]):
            if any(_near_polygon(p, (x, z), max(step) / 2) for p in polygons):
                out.append((float(x), float(z)))
    return out


def _near_polygon(polygon, point, margin):
    """
    If the point is inside the polygon or within `margin` metres of one of its vertices
    """
    x, z = point
    inside = False
    n = len(polygon)
    for i in range(n):
        ax, az = polygon[i]
        bx, bz = polygon[(i + 1) % n]
        if (az > z) != (bz > z) and x < (bx - ax) * (z - az) / (bz - az) + ax:
            inside = not inside
    if inside:
        return True
    return bool((np.hypot(polygon[:, 0] - x, polygon[:, 1] - z) <= margin).any())


class BigmapScan(BigMap):
    def bigmap_markers(self, kinds=None, finder=None):
        """
        Markers on the current view, once the map stops adding the ones far from the player.

        Args:
            kinds (list[MapMarkerType]): Types to name the markers by, None for the dynamic ones
            finder (MarkerFinder): To reuse one

        Returns:
            list[Marker]: With world positions, [] if the view cannot be localised

        Pages:
            in: page_bigmap
        """
        if finder is None:
            finder = MarkerFinder(kinds if kinds is not None else
                                  [k for k in MapMarkerType.instances.values() if k.dynamic or k.icon_files])
        found = []
        settle = Timer(SETTLE_SECONDS, count=2).start()
        for _ in self.loop(timeout=8):
            view = self.bigmap_locate(labels=False)
            if view is None:
                return []
            current = finder.find(self.device.image, view, panel=self.appear(BIGMAP_DETAIL_CHECK))
            if len(current) > len(found):
                found = current
                settle.reset()
            if settle.reached():
                break
        return found

    def bigmap_scan(self, plane, kinds=None):
        """
        Every marker the big map shows on a plane.

        Args:
            plane (MapPlane):
            kinds (list[MapMarkerType]): Types to name the markers by, None for all with an icon

        Returns:
            list[Marker]: One per marker, with world positions; the static ones carry their marker id

        Pages:
            in: Any
            out: page_bigmap
        """
        logger.hr(f'Bigmap scan {plane.cn}', level=2)
        if not self.bigmap_plane_set(plane):
            return []
        if self.bigmap_zoom_changed():
            self.ui_goto_main()
            self.bigmap_plane_set(plane)
        finder = MarkerFinder(kinds if kinds is not None else
                              [k for k in MapMarkerType.instances.values() if k.icon_files])
        points = scan_points(plane)
        found = []
        for index, point in enumerate(points):
            logger.info(f'Bigmap scan view {index + 1}/{len(points)} at ({point[0]:.0f}, {point[1]:.0f})')
            screen = self.bigmap_goto(point, area=(SCREEN_CENTRE[0] - 120, SCREEN_CENTRE[1] - 80,
                                                   SCREEN_CENTRE[0] + 120, SCREEN_CENTRE[1] + 80))
            if screen is None:
                continue
            found += self.bigmap_markers(finder=finder)
        markers = merge_markers([m for m in found if m.position is not None])
        for marker in markers:
            logger.info(f'Bigmap marker {marker}')
        logger.attr('BigmapMarkers', len(markers))
        return markers
