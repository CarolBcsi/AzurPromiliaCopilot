from tasks.home.keywords import HomeBuilding
from tasks.home.produce import PRODUCTION_BUILDINGS, item_recipe, production_needs, recipe_buildings
from tasks.item.keywords import Item

BRONZE = ('common_item', 353016)  # 青铜锭
WIND_COPPER = ('common_item', 353000)  # 风铜锭
WIND_ORE = ('common_item', 303000)  # 风铜矿
CHARCOAL = ('common_item', 350006)  # 木炭
CHIME = ('common_item', 1200017)  # 浮音风铃
STONE_BRICK = ('common_item', 351000)  # 尘石砖


def names(keys):
    return [Item.find(k[1]).cn for k in keys]


class TestRecipes:
    def test_buildings(self):
        for building in PRODUCTION_BUILDINGS.values():
            assert HomeBuilding.find(building)
        assert [b.cn for b in recipe_buildings(item_recipe(BRONZE))] == ['熔炉', '熔炼铺']
        assert [b.cn for b in recipe_buildings(item_recipe(CHIME))] == ['工作台', '工作室']

    def test_raw(self):
        # ores come from gathering
        assert item_recipe(WIND_ORE) is None
        # 木炭 from 软木 or 硬木
        recipe = item_recipe(CHARCOAL)
        assert recipe.materials == ()
        assert names(recipe.choices[0]) == ['软木', '硬木']


class TestPlan:
    def test_chain(self):
        # 5 浮音风铃 = 15 风铜锭 = 45 风铜矿 + 15 木炭 = 15 软木
        make, raw = production_needs({CHIME: 5})
        assert list(make) == [CHARCOAL, WIND_COPPER, CHIME]
        assert make == {CHARCOAL: 15, WIND_COPPER: 15, CHIME: 5}
        assert raw == {WIND_ORE: 45, ('common_item', 300000): 15}

    def test_choice_is_raw(self):
        # 闪锡矿 takes 3 风铜矿 and any element particle, a currency that is not made for orders
        make, raw = production_needs({BRONZE: 1})
        # materials before the ingot
        assert sorted(names(make)[:2]) == ['木炭', '闪锡矿'] and names(make)[2] == '青铜锭'
        assert make[('common_item', 303001)] == 2
        assert raw[WIND_ORE] == 2 * 3 + 1
        assert raw[('currency', 700)] == 2

    def test_nothing_missing(self):
        assert production_needs({STONE_BRICK: 0}) == ({}, {})
