from tasks.home.keywords import HomeBuilding
from tasks.home.produce import item_recipe, material_keys, production_buildings, production_needs, recipe_buildings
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
        # the production groups of the data: 熔炉 4, 熔炼铺 17, 烹饪锅 9
        groups = production_buildings()
        assert (groups[4].cn, groups[17].cn, groups[9].cn) == ('熔炉', '熔炼铺', '烹饪锅')
        assert all(isinstance(b, HomeBuilding) for b in groups.values())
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

    def test_multi_need_order_and_satiety_time_sort(self):
        from tasks.home.keywords import HomeOrder, HomeProduct
        from tasks.home.produce import order_production_cost, order_sort_key, plan_priority_needs

        # Extracted satiety field on HomeProduct matches game data
        assert HomeProduct.find(309002).satiety == 1  # 月麻布
        assert HomeProduct.find(301002).satiety == 1  # 木炭
        assert HomeProduct.find(304006).satiety == 2  # 青铜锭
        assert HomeProduct.find(304003).satiety == 3  # 镜铁锭
        assert HomeProduct.find(304005).satiety == 4  # 空铁锭

        # Multi-need order (烟花工坊大采购): BOTH 闪硝矿 (303008) and 苍火黄矿 (303005) are tracked
        fw = HomeOrder.find(1104045)
        p1 = plan_priority_needs([(fw, (5, 13), (25, 83))], {}, {})
        assert p1['order_need'] == {('common_item', 303008): 25, ('common_item', 303005): 83}
        assert p1['order_have'] == {('common_item', 303008): 5, ('common_item', 303005): 13}
        assert p1['raw'] == {('common_item', 303008): 20, ('common_item', 303005): 70}
        # Legacy single-int counter fallback still includes all needs
        p1_legacy = plan_priority_needs([(fw, 5, 25)], {}, {})
        assert p1_legacy['order_need'] == {('common_item', 303008): 25, ('common_item', 303005): 83}

        # Same tier (lv=2) & same reward (25,000 coins): 月麻布×30 (30 sat, 90s) runs before 木炭×800 (800 sat, 2400s)
        cloth_25k = next(o for o in HomeOrder.instances.values() if o.cn == '月麻布大量供应')
        brick_25k = next(o for o in HomeOrder.instances.values() if o.cn == '尘石砖大量供应')
        bronze_25k = next(o for o in HomeOrder.instances.values() if o.cn == '青铜锭大量供应')
        charcoal_25k = next(o for o in HomeOrder.instances.values() if o.cn == '木炭大量供应')
        high_40k = next(o for o in HomeOrder.instances.values() if o.cn == '浮音风铃委托')
        assert order_production_cost(cloth_25k, 0, 30) == (30, 90)
        assert order_production_cost(charcoal_25k, 0, 800) == (800, 2400)
        assert order_production_cost(bronze_25k, 0, 62) == (434, 1302)

        ranks = [3, 2, 1]
        demands = [
            (charcoal_25k, 0, 800),
            (bronze_25k, 0, 62),
            (brick_25k, 0, 160),
            (cloth_25k, 0, 30),
            (high_40k, 0, 5),
        ]
        ordered = sorted(demands, key=lambda d: order_sort_key(d, ranks))
        assert [d[0].cn for d in ordered] == [
            '浮音风铃委托', '月麻布大量供应', '尘石砖大量供应', '青铜锭大量供应', '木炭大量供应',
        ]


from alasio.testing.screenshot import image  # noqa: E402

from assets.home.cook.asset import COOK_FINISHED, COOK_START  # noqa: E402
from assets.home.produce.asset import PRODUCE_CHECK, PRODUCE_LOCKED  # noqa: E402
from tasks.base.page import page_home_cook, page_home_produce  # noqa: E402
from tasks.home.home import Home  # noqa: E402
from tasks.home.keywords import HomeBuilding as Building  # noqa: E402
from tasks.home.panel import PanelTabs, parse_material  # noqa: E402


def center(button):
    x1, y1, x2, y2 = button.area
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestPanel:
    def test_parse_material(self):
        assert parse_material('2850/3') == (2850, 3)
        assert parse_material('2.1万/1') == (21000, 1)
        assert parse_material('0/2') == (0, 2)
        assert parse_material('拥有数量') is None

    @image('home/produce_furnace_bronze.webp')
    def test_furnace_bronze(self, main: Home):
        # 熔炉, a list of recipes; 青铜锭 takes 闪锡矿 x2, 木炭 x1, 风铜矿 x1
        assert main.ui_get_current_page() == page_home_produce
        assert main.panel_selected(item_recipe(BRONZE).cn)
        assert main.panel_materials() == [(0, 2), (0, 1), (5564, 1)]
        assert main.panel_idle_rows() == 4
        # the name is inside the cell of a list
        assert Building.find('熔炉').list_type == 2
        x, y = center(main.panel_recipe_cell(item_recipe(STONE_BRICK).cn, grid=False))
        assert 600 < x < 660 and 165 < y < 185

    @image('home/produce_bronze_counters.webp')
    def test_bronze_counters(self, main: Home):
        # "67/1" of 木炭 read as "6771" on the loose box
        assert main.panel_selected(item_recipe(BRONZE).cn)
        assert main.panel_materials() == [(134, 2), (67, 1), (6421, 1)]

    @image('home/produce_furnace_charcoal.webp')
    def test_furnace_charcoal(self, main: Home):
        # 木炭 from 软木, shown in 万
        assert main.panel_selected(item_recipe(CHARCOAL).cn)
        assert main.panel_materials() == [(21000, 1)]

    @image('home/produce_bench_goods.webp')
    def test_bench_goods(self, main: Home):
        # 工作台, tab 商品: a grid, the picture above the name
        assert main.ui_get_current_page() == page_home_produce
        # the third of its four tabs is drawn orange
        assert PanelTabs(4).get(main) == 2
        x, y = center(main.panel_recipe_cell(item_recipe(CHIME).cn))
        assert abs(x - 741) < 15 and abs(y - 360) < 25
        x, y = center(main.panel_recipe_cell(item_recipe(('common_item', 1200001)).cn))  # 苗鸡木雕
        assert abs(x - 529) < 15 and abs(y - 360) < 25

    @image('home/produce_brick_done.webp')
    def test_done(self, main: Home):
        assert main.appear(COOK_FINISHED)
        assert main.panel_idle_rows() == 3
        assert main.appear(COOK_START)

    @image('home/produce_brick_working.webp')
    def test_working(self, main: Home):
        assert not main.appear(COOK_FINISHED)
        assert main.panel_idle_rows() == 3
        # the first row makes 10 尘石砖, 1 done, 09秒 left
        assert main.panel_finish_times() == [9]
        assert main.panel_busy_seconds() == 9

    @image('home/produce_stove.webp')
    def test_stove_no_kibo(self, main: Home):
        # 元素石炉 with nobody stationed: no 生产效率 label, the start bar tells the panel
        assert main.ui_get_current_page() == page_home_produce
        assert main.panel_idle_rows() == 4
        assert main.panel_busy_seconds() == 0
        # 细碎的星结之辉: the element particle (a choice) comes before the fixed material
        assert main.panel_materials() == [(1393, 1), (3436, 15)]
        x, y = center(main.panel_recipe_cell(item_recipe(('common_item', 303001)).cn))  # 闪锡矿
        assert abs(x - 529) < 15 and abs(y - 200) < 30

    @image('home/cook_finished.webp')
    def test_cook_is_found_first(self, main: Home):
        assert main.ui_get_current_page() == page_home_cook

    @image('home/produce_card_locked.webp')
    def test_card_locked(self, main: Home):
        assert main.ui_get_current_page() == page_home_produce
        assert not main.appear(PRODUCE_CHECK)
        assert main.appear(PRODUCE_LOCKED)
        assert main.panel_is_locked()
        assert main.panel_selected('闪耀的星结卡')
        main.device.screenshot = lambda: main.device.image
        main.device.drag = lambda *args, **kwargs: None
        assert main.panel_card([15, 2, 2]) == (22, [(1611, 15), (0, 2), (0, 2)])
        names = ['普通的星结卡', '奇特的星结卡', '精美的星结卡', '珍贵的星结卡', '出众的星结卡', '闪耀的星结卡']
        assert main.panel_visible_recipes(names + ['无瑕的星结卡'], tab=1, tabs=3, grid=False) == set(names)


class TestMaterialKeys:
    def test_choice_first(self):
        # 闪锡矿: the card shows the element particle (a choice) before 风铜矿 x3
        recipe = item_recipe(('common_item', 303001))
        assert material_keys(recipe, [(1395, 1), (6824, 3)]) == [('currency', 700), WIND_ORE]
        # 青铜锭: fixed materials in the order of the data
        assert material_keys(item_recipe(BRONZE), [(0, 2), (0, 1), (6422, 1)]) == [
            ('common_item', 303001), CHARCOAL, WIND_ORE]
        assert material_keys(item_recipe(BRONZE), [(0, 2)]) == [None]

    @image('home/produce_quantity_29.webp')
    def test_quantity_typed(self, main: Home):
        # 29 typed into the card of 闪锡矿 (live 2026-12-03): the box of the field reads 29, the old one read 20;
        # the row of goods is at y=561
        assert main.panel_quantity_row() == 561
        assert main.panel_quantity_ocr(561).ocr_single_line(main.device.image) == 29

    @image('home/produce_quantity_29.webp')
    def test_wrapped_caption_unselected(self, main: Home):
        # 细碎的星结之辉 wraps as "细碎的星结之" + "辉" above the tile (col 1 row 1)
        x, y = center(main.panel_recipe_cell(item_recipe(('common_item', 312001)).cn))
        assert 400 < x < 460 and 160 < y < 220

    @image('home/produce_stove.webp')
    def test_wrapped_caption_stove(self, main: Home):
        x, y = center(main.panel_recipe_cell(item_recipe(('common_item', 312001)).cn))
        assert 400 < x < 460 and 160 < y < 220
