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

    def test_progression_buildings_unlock_order(self):
        from tasks.home.keywords import HomeTechnology
        expected = (2009, 2024, 13012, 2020, 2022, 2021, 2023, 2027, 13013)
        for bid in expected:
            assert bid in CONSTRUCT_ORDER
        # Verify appended progression buildings are ordered by non-decreasing tech player_level (15 <= 20 <= 30 <= 45)
        levels = []
        for bid in expected:
            rec = building_recipe(HomeBuilding.find(bid))
            tech = HomeTechnology.instances.get(rec.technology)
            levels.append(tech.player_level if tech else rec.player_level)
        assert levels == sorted(levels)
        assert levels[0] == 15 and levels[1] == 20 and levels[-1] == 45

    def test_benches(self):
        # 熔炼铺 / 制革铺 / 纺织铺 / 料理铺 and the mines of 镜铁 and 空铁 are made only at the 工作室 (production group
        # 20): the chains of 镜铁锭, 坚岩砖, 空铁锭 and 精鞣皮革 of the big orders need them
        from tasks.home.construct import construct_benches
        level = HomeLevel.find('HomeLevel_59')
        caps = {b: level.cap(b) for b in CONSTRUCT_ORDER if level.cap(b)}
        benches = dict(construct_benches(caps))
        assert set(benches) == {1000, 2023}
        assert {2020, 2021, 2022, 2027, 13012, 13013} == set(benches[2023])
        # the 工作室 itself is crafted at the 工作台
        assert 2023 in benches[1000] and 2004 in benches[1000]
        assert set(benches[1000]) | set(benches[2023]) == set(caps)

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


class TestMaterials:
    def test_refs(self):
        from tasks.home.construct import material_refs
        # 元素星楔: 风铜矿 x20 and 尘石 x10, by what one needs
        recipe = building_recipe(HomeBuilding.find(8001))
        assert material_refs(recipe.materials, [(3834, 10), (7800, 20)]) == [
            ('common_item', 301000), ('common_item', 303000)]
        assert material_refs(recipe.materials, [(3834, 7)]) == [None]

    def test_product_short(self):
        # 奇波展示台 needs 尘石砖 x5, a product: none in stock (live 2026-12-03 23:02), HomeProduce makes it, the
        # reserve of the raw materials does not apply to it
        from module.config.config import Config
        from tasks.home.construct import HomeConstruct
        from collections import Counter
        main = HomeConstruct.__new__(HomeConstruct)
        main.config = Config('template', task='Home')
        main.home_needs = Counter()
        main.construct_make = {}
        main.loop = lambda skip_first=False, timeout=0: iter(range(3))
        main.panel_selected = lambda name: True
        main.panel_card = lambda needs, quantity=True: (0, [(0, 5)])
        assert not main.construct_one(HomeBuilding.find(13010), card=None, reserve=100)
        assert main.construct_make == {('common_item', 351000): 5}
        assert main.home_needs == {}
        # a raw material short goes to Gather with the reserve
        main.panel_card = lambda needs, quantity=True: (0, [(7800, 20), (50, 10)])
        assert not main.construct_one(HomeBuilding.find(8001), card=None, reserve=100)
        assert main.home_needs == {('common_item', 301000): 60}
