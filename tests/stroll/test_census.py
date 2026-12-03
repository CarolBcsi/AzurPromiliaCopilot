import math

import pytest
from alasio.testing.screenshot import image

from module.config.config_file import ConfigFile
from tasks.chest.indicator import CAMERA_FOV, SCREEN_CENTRE_X
from tasks.map.control.waypoint import GotoController
from tasks.stroll.census import CENSUS_MERGE, Census
from tasks.stroll.stroll import Stroll


class FakeResult:
    def __init__(self, camera):
        self.camera = camera


class FakeMinimap:
    def __init__(self, plane, camera):
        self.plane = plane
        self.result = FakeResult(camera)


def census(tmp_path):
    return Census(ConfigFile('test', 'census', folder=str(tmp_path)))


def test_census(tmp_path):
    c = census(tmp_path)
    assert c.add(100000, 'chest', (10., 10.), now=100)
    # Seen again a few metres off: the same chest, its position the mean of the sightings
    assert not c.add(100000, 'chest', (10. + CENSUS_MERGE / 2, 10.), now=200)
    assert c.add(100000, 'chest', (10. + CENSUS_MERGE * 3, 10.), now=300)
    rows = c.rows(100000, 'chest')
    assert len(rows) == 2
    assert rows[0][1] == 12. and rows[0][3:] == [100, 200, 2]
    assert c.rows(100000, 'chest', since=250) == [rows[1]]
    assert c.rows(101000) == []
    c.save()
    assert census(tmp_path).rows(100000, 'chest') == rows


class TestCensusLook:
    @image('stroll/census_chest.webp')
    def test_chest(self, main: Stroll, tmp_path):
        # A closed chest 16 m away on screen, left of the centre: placed by the camera of the view cone
        main.__dict__['minimap'] = FakeMinimap(100000, camera=0.)
        main.__dict__['stroll_census'] = census(tmp_path)
        main.stroll_plane_id = 100000
        main.stroll_census_look((0., 0.))
        rows = main.stroll_census.rows(100000, 'chest')
        assert len(rows) == 1
        _, x, z, *_ = rows[0]
        assert math.hypot(x, z) == pytest.approx(16., abs=0.2)
        focal = SCREEN_CENTRE_X / math.tan(math.radians(CAMERA_FOV / 2))
        bearing = math.degrees(math.atan2(x, z))
        expected = GotoController.CONE_OFFSET + math.degrees(math.atan2(338 - SCREEN_CENTRE_X, focal))
        assert abs(bearing - expected) < 2.

    @image('chest/indicator.webp')
    def test_off_screen(self, main: Stroll, tmp_path):
        # The indicator at the edge with its arrow: no bearing, nothing recorded
        main.__dict__['minimap'] = FakeMinimap(100000, camera=0.)
        main.__dict__['stroll_census'] = census(tmp_path)
        main.stroll_plane_id = 100000
        main.stroll_census_look((0., 0.))
        assert main.stroll_census.rows(100000) == []

    @image('stroll/census_chest.webp')
    def test_no_camera(self, main: Stroll, tmp_path):
        main.__dict__['minimap'] = FakeMinimap(100000, camera=None)
        main.__dict__['stroll_census'] = census(tmp_path)
        main.stroll_plane_id = 100000
        main.stroll_census_look((0., 0.))
        assert main.stroll_census.rows(100000) == []

