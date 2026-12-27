from types import SimpleNamespace

import numpy as np
import pytest
from alasio.testing.screenshot import image

from module.config.config import Config

from tasks.map.bigmap.bigmap import BigMap
from tasks.map.bigmap.markers import Marker, MarkerFinder, MarkerIcon, merge_markers, overlays
from tasks.map.bigmap.scan import BigmapScan, areas_meet, scan_points, scan_views
from tasks.map.bigmap.view import locate_texture
from tasks.map.keywords import MapMarkerType, MapPlane
from tests.sim import SimDevice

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


class TestWanted:
    KIBO = [MapMarkerType.find(i) for i in (92, 99, 97)]

    @image('map/bigmap/elites.webp')
    def test_same_kibo(self, main: BigMap):
        """The special kibo a search for them finds are those the comparison with every icon finds, nothing else"""
        shot = main.device.image.copy()
        for kind, x, y in ((92, 420, 300), (92, 470, 305), (97, 500, 500), (92, 900, 420)):
            rgb, mask = MarkerIcon.get(MapMarkerType.find(kind).icon_files[0]).templates[0]
            h, w = rgb.shape[:2]
            crop = shot[y:y + h, x:x + w]
            crop[mask > 0] = rgb[mask > 0]
        view = locate_texture(shot, VALLEY)

        def kibo(finder):
            return sorted((m.kind.id, m.point, m.similarity) for m in finder.find(shot, view)
                          if m.kind in self.KIBO)

        finder = MarkerFinder([kind for kind, _ in FINDER.icons], wanted=self.KIBO)
        found = kibo(finder)
        assert len(found) == 4 and found == kibo(FINDER)
        # The others are not named, the static ones are there by their place
        rest = [m for m in finder.find(shot, view) if m.kind not in self.KIBO]
        assert rest and all(m.static for m in rest) and finder.overlays > len(rest) + 2

    @image('map/bigmap/elites.webp')
    def test_no_kibo(self, main: BigMap, monkeypatch):
        finder = MarkerFinder([kind for kind, _ in FINDER.icons], wanted=self.KIBO)
        # The slow comparison is not made at all
        monkeypatch.setattr(finder, 'name', lambda *args, **kwargs: pytest.fail('compared with all icons'))
        assert all(m.static for m in finder.find(main.device.image, locate_texture(main.device.image, VALLEY)))


    @pytest.mark.parametrize('wanted', [KIBO, None])
    @image('map/bigmap/elites.webp')
    def test_notice_card(self, main: BigMap, wanted):
        """
        The card 珍迹奇波 在新芽山谷周边出没 left of the buttons has the icon of the marker. While it fades in, an
        overlay that reaches round it took the icon for a marker (live 12-22), at (1008, 498)
        """
        shot = main.device.image.copy()
        rgb, mask = MarkerIcon.get(MapMarkerType.find(97).icon_files[0]).templates[0]
        h, w = rgb.shape[:2]
        crop = shot[498 - h // 2:498 - h // 2 + h, 1008 - w // 2:1008 - w // 2 + w]
        crop[mask > 0] = rgb[mask > 0]
        shot[425:560, 900:966] = shot[425:452, 900:1060] = (255, 240, 200)
        view = locate_texture(shot, VALLEY)
        assert any(x1 < 980 and x2 > 1036 and y1 < 473 and y2 > 523 for _, (x1, y1, x2, y2) in overlays(shot, view))
        icons = self.KIBO if wanted is None else [kind for kind, _ in FINDER.icons]
        assert not [m for m in MarkerFinder(icons, wanted=wanted).find(shot, view) if m.kind in self.KIBO]


class OpeningMap(SimDevice):
    """
    A map that opens at 0 s and draws one marker after the other. The picture only tells how many there are

    Attributes:
        drawn (list[float]): Seconds after the opening
        lost (tuple[float, float]): Seconds in which the picture shows no map
    """
    screenshot_cost = .6
    drawn = ()
    lost = (99, 99)

    def render(self):
        now = self.clock.now - 1000
        shown = 255 if self.lost[0] <= now < self.lost[1] else sum(now >= seconds for seconds in self.drawn)
        return np.full((720, 1280, 3), shown, np.uint8)


class OpeningFinder:
    overlays = None

    def find(self, shot, view, panel=False):
        self.overlays = 10 + int(shot[0, 0, 0])
        return [Marker(kind=TestWanted.KIBO[0], point=(k, 0), position=(100. * k, 0.), similarity=.9)
                for k in range(self.overlays - 10)]


class TestAll:
    """bigmap_markers_all(): an attack follows on what it does not find"""

    def look(self, clock, **states):
        clock.now = 1000.
        device = OpeningMap(clock)
        for name, value in states.items():
            setattr(device, name, value)
        scan = BigmapScan(Config('template'), device=device)
        scan.appear = lambda button: False

        def locate(labels):
            view = None if scan.device.image[0, 0, 0] == 255 else SimpleNamespace(at=clock.now)
            scan.view = view or scan.view
            return view

        scan.bigmap_locate = locate
        scan.device.screenshot()
        found, complete = scan.bigmap_markers_all(OpeningFinder())
        if complete:
            # The view is that of the last picture
            assert scan.view.at == clock.now
        return len(found), complete, clock.now - 1000

    @pytest.mark.parametrize('drawn, least, most', [
        # Nothing at all takes the 6 s, one that comes after 5 s two more from there. Each is found once
        ((), 6, 9), ((0, 0, 1), 6, 9), ((0, 5), 7, 10), ((0, 3, 5, 6.5), 8.5, 11.5)])
    def test_drawn_late(self, clock, drawn, least, most):
        found, complete, seconds = self.look(clock, drawn=drawn)
        assert complete and found == len(drawn) and least <= seconds < most

    def test_still_drawing(self, clock):
        found, complete, seconds = self.look(clock, drawn=[k * 1.5 for k in range(20)])
        # What was seen is told, the census wants every special kibo
        assert not complete and found >= 9 and 15 <= seconds < 20

    def test_not_located(self, clock):
        assert self.look(clock, drawn=(0,), lost=(3, 99))[:2] == (1, False)
        # Only while it opened
        assert self.look(clock, drawn=(0,), lost=(0, 3))[:2] == (1, True)


class TestScan:
    FRIS = MapPlane.find(101000)
    # The zoom of the scan, live 12-22
    PX_PER_M = 1.726

    def test_views_inside_the_map(self):
        views = scan_views(self.FRIS, self.PX_PER_M)
        # 52 views before, 21 of them off the map: it scrolls to these centres and no further (live 12-22)
        assert 35 <= len(views) <= 40
        assert max(x for (x, _), _ in views) == pytest.approx(1478, abs=2)
        assert max(z for (_, z), _ in views) == pytest.approx(1641, abs=2)
        assert min(z for (_, z), _ in views) == pytest.approx(-441, abs=2)
        # Nothing of the regions is left out
        step = (976 / self.PX_PER_M, 530 / self.PX_PER_M)
        for x, z in scan_points(self.FRIS, step=step):
            assert any(a[0] < x < a[2] and a[1] < z < a[3] for _, a in views)

    def scan(self, monkeypatch, areas=None, stop_after=None, lost=(), blind=()):
        """
        Args:
            lost, blind (tuple[int]): Views, from 1, that do not come on screen, that are not located once there
        """
        main = BigmapScan(Config('template'), device=SimDevice())
        visited = []
        monkeypatch.setattr('tasks.map.bigmap.scan.turn_stopped',
                            lambda config: stop_after is not None and len(visited) >= stop_after)
        monkeypatch.setattr('tasks.map.bigmap.scan.fog_ratio', lambda shot: 0.)
        main.bigmap_plane_set = lambda plane: True
        main.bigmap_zoom_changed = lambda: False
        main.bigmap_zoom_set = lambda percent: True
        main.view = SimpleNamespace(px_per_m=self.PX_PER_M)

        def markers(finder, settle=True):
            if len(visited) not in blind:
                finder.overlays = 0
            return []

        def goto(point, **kwargs):
            visited.append(point)
            return None if len(visited) in lost else (640, 360)

        main.bigmap_markers = markers
        main.bigmap_goto = goto
        assert main.bigmap_scan(self.FRIS, wanted=TestWanted.KIBO, areas=areas) == []
        return main, visited

    def test_areas(self, monkeypatch):
        # A camp and the 50 m around it: the view it is in, and those it reaches into
        area = (350., 1000., 450., 1100.)
        main, visited = self.scan(monkeypatch, areas=[area])
        assert 1 <= len(visited) <= 4 and len(main.bigmap_scanned) == len(visited) and not main.bigmap_missed
        assert all(areas_meet(area, seen) for seen in main.bigmap_scanned)

    def test_stop(self, monkeypatch):
        main, visited = self.scan(monkeypatch, stop_after=2)
        assert len(visited) == 2 and len(main.bigmap_scanned) == 2
        assert len(main.bigmap_missed) == len(scan_views(self.FRIS, self.PX_PER_M)) - 2

    def test_missed(self, monkeypatch):
        main, visited = self.scan(monkeypatch, lost=(1,), blind=(3,))
        views = [covered for _, covered in scan_views(self.FRIS, self.PX_PER_M)]
        assert main.bigmap_missed == [views[0], views[2]] and len(main.bigmap_scanned) == len(visited) - 2
        # The map did not open: nothing was looked at
        area = (350., 1000., 450., 1100.)
        main.bigmap_plane_set = lambda plane: False
        assert main.bigmap_scan(self.FRIS, wanted=TestWanted.KIBO, areas=[area]) == []
        assert main.bigmap_missed == [area] and main.bigmap_scanned == []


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
