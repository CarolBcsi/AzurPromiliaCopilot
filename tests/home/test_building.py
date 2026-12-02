from alasio.testing.screenshot import image

from assets.home.produce.asset import BUILDING_COLLECT
from tasks.home.home import Home
from tasks.home.keywords import HomeBuilding


def center(button):
    x1, y1, x2, y2 = button.area
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestBuildingList:
    @image('home/building.webp')
    def test_find(self, main: Home):
        # NO.5 烹饪锅, the tile under its name, where BUILDING_GOTO_COOK clicks (450, 470, 640, 560)
        x, y = center(main.building_find(HomeBuilding.find('烹饪锅')))
        assert abs(x - 545) < 15 and abs(y - 515) < 15
        x, y = center(main.building_find(HomeBuilding.find('工作台')))
        assert abs(x - 255) < 15 and abs(y - 260) < 15

    @image('home/building.webp')
    def test_collect_shows(self, main: Home):
        # 一键收取 above the chest: goods are ready in some building
        assert main.appear(BUILDING_COLLECT)

    @image('home/building_collected.webp')
    def test_collected(self, main: Home):
        # nothing to take, every name shows
        assert not main.appear(BUILDING_COLLECT)
        x, y = center(main.building_find(HomeBuilding.find('风铜矿场')))
        assert 800 < x < 880 and 480 < y < 560
