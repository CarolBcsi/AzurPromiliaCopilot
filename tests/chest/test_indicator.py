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

    @image('base/world_day.webp')
    def test_none(self, main: ModuleBase):
        assert chest_indicators(main) == []

    @image('map/bigmap/arrival.webp')
    def test_not_on_map(self, main: ModuleBase):
        assert chest_indicators(main) == []
