from alasio.testing.screenshot import image

from module.base.base import ModuleBase
from tasks.chest.indicator import chest_indicators


class TestIndicator:
    @image('chest/indicator.webp')
    def test_indicator(self, main: ModuleBase):
        # The gold chest 400359 on the cliff of 缘岩山地, 20 m away, off screen to the left
        found = chest_indicators(main)
        assert len(found) == 1
        indicator = found[0]
        assert abs(indicator.point[0] - 222) < 5 and abs(indicator.point[1] - 375) < 5
        assert indicator.distance == 20
        assert indicator.side == 'left'

    @image('chest/above.webp')
    def test_above_diagonal_arrow(self, main: ModuleBase):
        # Diagonal green arrow on the top arc of the circular HUD orbit ring ((732, 136), offset (+11, -29))
        found = chest_indicators(main)
        assert len(found) == 1
        assert found[0].distance == 4
        assert found[0].side == 'up'

    @image('base/world_day.webp')
    def test_none(self, main: ModuleBase):
        assert chest_indicators(main) == []

    @image('map/bigmap/arrival.webp')
    def test_not_on_map(self, main: ModuleBase):
        assert chest_indicators(main) == []


class TestIndicatorPosition:
    def test_bearing(self):
        from tasks.chest.indicator import ChestIndicator, indicator_position
        # Straight ahead, the camera to the north: 10 m north of the player
        ahead = indicator_position(ChestIndicator((640, 300), 10), (5., 5.), 0.)
        assert abs(ahead[0] - 5.) < 1e-6 and abs(ahead[1] - 15.) < 1e-6
        # At the right edge of the screen, half the field of view to the right; the camera to the east
        right = indicator_position(ChestIndicator((1280, 300), 10), (0., 0.), 90., focal=640.)
        assert abs(right[0] - 7.07) < 0.01 and abs(right[1] + 7.07) < 0.01
        # Up or down arrows still give the bearing, side arrows and unreadable distances do not
        assert indicator_position(ChestIndicator((640, 30), 10, 'up'), (0., 0.), 0.) is not None
        assert indicator_position(ChestIndicator((20, 300), 10, 'left'), (0., 0.), 0.) is None
        assert indicator_position(ChestIndicator((640, 300), 0), (0., 0.), 0.) is None
