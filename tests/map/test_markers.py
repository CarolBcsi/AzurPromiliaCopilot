from alasio.testing.screenshot import image

from tasks.map.bigmap.bigmap import BigMap
from tasks.map.bigmap.markers import Marker, MarkerFinder, merge_markers, overlays
from tasks.map.bigmap.scan import scan_points
from tasks.map.bigmap.view import locate_texture
from tasks.map.keywords import MapMarkerType, MapPlane

VALLEY = MapPlane.find(100000)
VILLAGE = MapPlane.find(200000)
FINDER = MarkerFinder([k for k in MapMarkerType.instances.values() if k.icon_files])


def by_static(markers):
    return {m.static: m for m in markers if m.static}


class TestOverlays:
    @image('map/bigmap/open.webp')
    def test_overlays(self, main: BigMap):
        # The difference to the texture is what the map draws: icons and the remains of area names, no map
        found = overlays(main.device.image, locate_texture(main.device.image, VALLEY))
        assert 8 <= len(found) <= 20


class TestMarkers:
    @image('map/bigmap/open.webp')
    def test_static(self, main: BigMap):
        view = locate_texture(main.device.image, VALLEY)
        found = FINDER.find(main.device.image, view)
        static = by_static(found)
        # 狼嚎平原·星脉节点, 残迹深涧·简易节点, two shops, three collection buildings, the boss 角斗蜥
        assert {1000001, 1000012} <= set(static)
        assert static[1000001].kind.id == 2 and static[1000012].kind.id == 44
        assert len([m for m in found if m.static and m.kind.id == 9]) == 3
        assert len([m for m in found if m.static and m.kind.id == 3]) == 2
        assert len([m for m in found if m.static and m.kind.id == 11]) == 1
        # The quest NPCs have no icon in the data: unknown, with their place
        unknown = [m for m in found if m.kind is None]
        assert 1 <= len(unknown) <= 4
        assert all(m.position is not None for m in found)

    @image('map/bigmap/village.webp')
    def test_village(self, main: BigMap):
        view = locate_texture(main.device.image, VILLAGE)
        found = FINDER.find(main.device.image, view)
        static = by_static(found)
        # The 星脉节点 and the two shops of the village, one marker each
        assert 2000001 in static
        assert len([m for m in found if m.static and m.kind.id == 3]) == 2
        assert len(found) == len({m.static or id(m) for m in found})

    @image('map/bigmap/fog_edge.webp')
    def test_fog(self, main: BigMap):
        # Under the fog the grey 雾叶密林·星脉节点 is found by its icon
        view = locate_texture(main.device.image, VALLEY)
        static = by_static(FINDER.find(main.device.image, view))
        assert 1000003 in static
        x, y = static[1000003].point
        assert abs(x - 483) < 4 and abs(y - 258) < 4

    @image('map/bigmap/arrival.webp')
    def test_player_is_no_marker(self, main: BigMap):
        view = locate_texture(main.device.image, VALLEY)
        found = FINDER.find(main.device.image, view)
        # The orange arrow over the 星脉节点 is left out
        assert all(m.kind is not None or abs(m.point[0] - 640) > 25 or abs(m.point[1] - 358) > 25 for m in found)


class TestMerge:
    def test_merge(self):
        kind = MapMarkerType.find(91)
        a = Marker(kind=kind, point=(0, 0), position=(10., 10.), similarity=0.8)
        b = Marker(kind=kind, point=(0, 0), position=(13., 12.), similarity=0.9)
        c = Marker(kind=kind, point=(0, 0), position=(40., 10.), similarity=0.85)
        d = Marker(kind=None, point=(0, 0), position=(10., 10.), similarity=0.4)
        merged = merge_markers([a, b, c, d])
        assert b in merged and a not in merged and c in merged and d in merged

    def test_scan_points(self):
        from tasks.map.bigmap.scan import SCAN_STEP_PX, SCAN_ZOOM
        # SCAN_ZOOM must stay >= 33% so zoom=(33, 100) markers (奇波蛋 91, 特殊奇波 92/99, 珍迹奇波 97) stay visible
        assert SCAN_ZOOM >= 33
        # The regions of 新芽山谷, at the opening zoom and zoomed out to 35 %
        for px_per_m, count in ((2.1215, (25, 35)), (1.685, (16, 26))):
            points = scan_points(VALLEY, step=(SCAN_STEP_PX[0] / px_per_m, SCAN_STEP_PX[1] / px_per_m))
            assert count[0] <= len(points) <= count[1]
            assert all(-1100 < x < 1100 and -1150 < z < 1050 for x, z in points)

    def test_bigmap_scan_forbids_zoom_out_to_15(self):
        import inspect
        from tasks.map.bigmap.scan import BigmapScan
        src = inspect.getsource(BigmapScan.bigmap_scan)
        assert 'allow_zoom_out=False' in src

    def test_large_overlay_cap_prevents_fog_stall(self):
        from tasks.map.bigmap.markers import LARGE_OVERLAY, MAX_LARGE_OVERLAY
        assert LARGE_OVERLAY < MAX_LARGE_OVERLAY <= 320


class TestElites:
    @image('map/bigmap/elites.webp')
    def test_elites(self, main: BigMap):
        # 未知气息·头目 and 未知气息·影 drawn next to each other near 木扎卡台地, the same icon, told apart by
        # the name under it
        view = locate_texture(main.device.image, VALLEY)
        found = [m for m in FINDER.find(main.device.image, view) if m.kind is not None and m.kind.id in (26, 28)]
        assert sorted(m.kind.id for m in found) == [26, 28]
        head = [m for m in found if m.kind.id == 26][0]
        shadow = [m for m in found if m.kind.id == 28][0]
        assert abs(head.point[0] - 1222) < 6 and abs(head.point[1] - 256) < 6
        assert abs(shadow.point[0] - 1169) < 6 and abs(shadow.point[1] - 316) < 6
        # In world metres, east of 倚风林地·星脉节点
        assert 340 < head.position[0] < 400 and -310 < head.position[1] < -270
        # The static markers of the view are named by their place
        static = by_static(FINDER.find(main.device.image, view))
        assert {1000002, 1000013} <= set(static)
