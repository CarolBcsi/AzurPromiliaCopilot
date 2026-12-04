from alasio.testing.screenshot import image

from assets.home.produce.asset import BUILDING_COLLECT
from tasks.home.building import BuildingLayoutRecord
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

    @image('home/building.webp')
    def test_bubbled_anchor_resolution(self, main: Home, tmp_path):
        # In building.webp, NO.2 星辉矿场 and NO.3 林果园 are covered by bubbles (unreadable to OCR),
        # while NO.1 / NO.4 / NO.5 are visible. A cached slot entry lets building_view_scan find NO.2 & NO.3.
        layout = BuildingLayoutRecord.for_config('bld_test', folder=str(tmp_path))
        mine = HomeBuilding.find('星辉矿场')
        orchard = HomeBuilding.find('林果园')
        layout.update_slots({2: mine.id, 3: orchard.id}, now=1000)
        found, anchors = main.building_view_scan(targets=[mine, orchard], layout=layout)
        assert [b.id for b, _, _ in found] == [mine.id, orchard.id]
        # NO.2 is in col 2 row 1, NO.3 is in col 3 row 1
        cx2, cy2 = center(found[0][1])
        cx3, cy3 = center(found[1][1])
        assert 480 < cx2 < 600 and 200 < cy2 < 300
        assert 770 < cx3 < 900 and 200 < cy3 < 300
        assert any(num == 4 for num, _ in anchors)

        # Layout persistence & known_absent check
        layout.mark_scanned({1: 1000, 2: mine.id, 3: orchard.id}, max_seen=6, now=1000)
        layout.save()
        reloaded = BuildingLayoutRecord.for_config('bld_test', folder=str(tmp_path))
        assert reloaded.slots_of(mine.id) == [2]
        assert reloaded.known_absent(2022, now=1200)
        assert not reloaded.known_absent(2022, now=1200 + 7 * 3600)
