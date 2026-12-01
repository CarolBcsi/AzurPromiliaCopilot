"""
Minimap localisation on captures of the world HUD (新芽山谷, plane 100000).

Ground truth: the landing point of 狼嚎平原·星脉节点 from the game tables (Teleport.landing); the other
captures are golden values of the tracker. A wrong prior and pages without the minimap must give an unknown
position, never a confident wrong one.
"""
import numpy as np
from alasio.testing.screenshot import image

from tasks.base.ui import UI
from tasks.map.keywords import Teleport
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff, distance, load_map

PLANE = 100000
WOLF_NODE = Teleport.find('狼嚎平原·星脉节点')


def track(image, prior, radius=None):
    tracker = MinimapTracker(PLANE)
    tracker.set_plane(PLANE, position=prior, radius=radius)
    return tracker.update(image, now=10.)


def track_global(image):
    """
    Returns:
        tuple[MinimapResult, MinimapResult]: First frame (unknown, a candidate), second frame (confirmed)
    """
    tracker = MinimapTracker(PLANE)
    return tracker.update(image, now=10.), tracker.update(image, now=10.3)


def assert_near(position, expected, metres):
    assert position is not None
    assert distance(position, expected) <= metres, f'{position} is not within {metres}m of {expected}'


class TestMinimapPosition:
    @image('map/minimap/landing_wolf_icons.webp')
    def test_teleport_landing(self, main: UI):
        # Many icons around the node, the blue crystal of the scene shows through the disc
        assert WOLF_NODE.plane_id == PLANE
        result = track(main.device.image, WOLF_NODE.landing)
        assert_near(result.position, WOLF_NODE.landing, 1.0)
        assert result.local
        assert result.similarity > 0.85
        # The view cone looks north after the teleport
        assert result.camera is not None and abs(angle_diff(result.camera, 14)) <= 10

    @image('map/minimap/landing_wolf_icons.webp')
    def test_teleport_landing_global(self, main: UI):
        first, second = track_global(main.device.image)
        assert first.position is None, 'a global fix waits for the next frame'
        assert_near(second.position, WOLF_NODE.landing, 1.0)
        assert not second.local

    @image('map/minimap/day_cone_east.webp')
    def test_day(self, main: UI):
        result = track(main.device.image, (-90., -510.))
        assert_near(result.position, (-92.7, -511.4), 0.5)
        assert result.similarity > 0.95
        assert abs(angle_diff(result.rotation, 143)) <= 8
        assert abs(angle_diff(result.camera, 82)) <= 10

    @image('map/minimap/day_cone_east.webp')
    def test_day_global(self, main: UI):
        _, second = track_global(main.device.image)
        assert_near(second.position, (-92.7, -511.4), 0.5)

    @image('map/minimap/night.webp')
    def test_night(self, main: UI):
        result = track(main.device.image, (-93., -512.))
        assert_near(result.position, (-93.3, -512.0), 0.5)
        assert abs(angle_diff(result.rotation, 232)) <= 8
        assert abs(angle_diff(result.camera, 142)) <= 10

    @image('map/minimap/running.webp')
    def test_running(self, main: UI):
        # The minimap does not zoom while running
        result = track(main.device.image, (-220.3, -611.0), radius=8)
        assert_near(result.position, (-220.8, -612.4), 0.5)
        assert result.similarity > 0.85

    @image('map/minimap/riding.webp')
    def test_riding(self, main: UI):
        result = track(main.device.image, (-224.0, -616.0), radius=8)
        assert_near(result.position, (-224.2, -618.6), 0.5)
        assert abs(angle_diff(result.rotation, 185)) <= 8
        assert abs(angle_diff(result.camera, 182)) <= 10


class TestMinimapUnknown:
    @image('map/minimap/landing_wolf_icons.webp')
    def test_wrong_prior(self, main: UI):
        # The true position is outside of every search window: unknown, not the best wrong place
        x, z = WOLF_NODE.landing
        for angle in range(0, 360, 45):
            prior = (x + 60 * np.sin(np.radians(angle)), z + 60 * np.cos(np.radians(angle)))
            for radius in (8, 20, 40):
                result = track(main.device.image, prior, radius=radius)
                assert result.position is None, f'prior {prior} radius {radius}: {result}'

    @image('map/minimap/bigmap_open.webp')
    def test_bigmap(self, main: UI):
        assert track(main.device.image, (-220., -612.)).position is None
        assert track_global(main.device.image)[1].position is None

    @image('base/menu.webp')
    def test_menu(self, main: UI):
        assert track(main.device.image, (-94.7, -512.8)).position is None
        assert track_global(main.device.image)[1].position is None


def test_map_transform():
    plane = load_map(PLANE)
    u, v = plane.world_to_image(*WOLF_NODE.landing)
    assert np.allclose(plane.image_to_world(u, v), WOLF_NODE.landing)
    # The map is drawn at 0.368 minimap px per texture px, 3.901 texture px per metre
    assert abs(plane.px_per_m - 8192 / 2100 * 0.368) < 0.001
    assert plane.is_walkable(*WOLF_NODE.landing)
    assert not plane.is_walkable(1040., 1000.)


def test_map_transform_matches_plane_keyword():
    # The image is the texture of MapPlane scaled to the minimap: the same offsets from the map centre
    from tasks.map.keywords import MapPlane
    keyword = MapPlane.find(PLANE)
    plane = load_map(keyword)
    tw, th = keyword.texture_size
    for x, z in ((-220., -611.9), (300., 400.), (-900., -1000.)):
        u, v = plane.world_to_image(x, z)
        tu, tv = keyword.world_to_map(x, z)
        ratio = plane.px_per_m / keyword.px_per_m
        assert abs((u - plane.centre_px[0]) - (tu - tw / 2) * ratio) < 1e-6
        assert abs((v - plane.centre_px[1]) - (tv - th / 2) * ratio) < 1e-6


class TestDetectPlane:
    @image('map/minimap/landing_wolf_icons.webp')
    def test_detect(self, main: UI):
        tracker = MinimapTracker()
        assert tracker.detect_plane(main.device.image) == PLANE
        result = tracker.update(main.device.image, now=10.)
        assert_near(result.position, WOLF_NODE.landing, 1.0)

    @image('base/menu.webp')
    def test_detect_none(self, main: UI):
        assert MinimapTracker().detect_plane(main.device.image) is None
