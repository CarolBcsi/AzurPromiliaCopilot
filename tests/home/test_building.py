from alasio.testing.screenshot import image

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
