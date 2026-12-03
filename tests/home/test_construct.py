from alasio.testing.screenshot import image

from tasks.home.construct import CONSTRUCT_ORDER, building_recipe
from tasks.home.home import Home
from tasks.home.keywords import HomeBuilding, HomeLevel


class TestConstruct:
    def test_recipes(self):
        for building in CONSTRUCT_ORDER:
            recipe = building_recipe(HomeBuilding.find(building))
            assert recipe is not None and recipe.materials
        assert building_recipe(HomeBuilding.find(13011)).cn == '闪锡矿场'

    @image('home/bench_buildings.webp')
    def test_cards(self, main: Home):
        # the 生产 tab of the 工作台 at home level 38
        level = HomeLevel.find('HomeLevel_38')
        caps = {b: level.cap(b) for b in CONSTRUCT_ORDER if level.cap(b)}
        cards = {HomeBuilding.find(b).cn: owned for b, (owned, _) in main.construct_cards(caps).items()}
        assert cards['闪锡矿场'] == 0 and cards['磨坊'] == 0
        assert cards['孵化桩'] == 1 and cards['纺车'] == 1 and cards['烹饪锅'] == 1 and cards['工作台'] == 1
        # a lost slash is read with the cap: 0/2, 2/3
        assert cards.get('元素星楔') == 0
        assert cards.get('夏露露风宿舍') == 2
