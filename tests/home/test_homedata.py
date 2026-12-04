"""
The homestead economy keywords generated from the game data: seeds with their full grow times and seed odds,
cooking with every ingredient, home levels and building limits, kibo labour, talents, prices, the seed shop,
forging, the ranch and the workbench's building recipes.
"""
from tasks.home.keywords import (HomeBuilding, HomeBuildingRecipe, HomeCooking, HomeFood, HomeForging,
                                 HomeLaborEfficiency,
                                 HomeLaborJob, HomeLaborType, HomeLevel, HomeProduct, HomeRanchDrop, HomeSeed,
                                 HomeSellPrice, HomeShopGoods, HomeTalent, HomeTechnology)
from tasks.item.keywords import Currency, Item
from tasks.kibo.keywords import KiboSpecies


def test_seeds():
    # Fruit trees: every grow stage and the pre-harvest stage to the first harvest, the pre-harvest stage again
    # after each harvest
    star, factor = HomeSeed.instances[58], HomeSeed.instances[83]
    assert (star.crop, star.grow_seconds, star.regrow_seconds, star.crop_type) == ('星语果树', 86400, 43200, 3)
    assert (factor.grow_seconds, factor.regrow_seconds, factor.size) == (172800, 86400, (4, 4))
    # A crop: harvested once, the seed odds of corpUpgrade (next star, same seed, none; ‱)
    wheat = HomeSeed.instances[1]
    assert (wheat.grow_seconds, wheat.regrow_seconds, wheat.seed_odds, wheat.size) == \
        (900, 0, (2000, 2000, 6000), (2, 2))
    assert wheat.next_star == 2 and wheat.field_types == (1, 3)
    top = next(s for s in HomeSeed.instances.values() if s.crop_id == wheat.crop_id and not s.next_star)
    assert top.seed_odds[0] == 0 and sum(top.seed_odds) == 10000


def test_cooking_and_food():
    wrap = HomeCooking.find('禽肉卷饼')
    extra = [m for m in wrap.materials if not m.quality]
    assert [Item.instances[i].cn for m in extra for i in m.items] == ['新鲜的禽肉'] and extra[0].amount == 1
    assert sum(1 for c in HomeCooking.instances.values() if any(not m.quality for m in c.materials)) == 41
    assert not hasattr(HomeFood.instances[next(iter(HomeFood.instances))], 'hero_satiety')


def test_levels_and_buildings():
    level = HomeLevel.find(18)
    # Fields: 旱田 24, 良田 4 at home level 18; a group whose limit does not grow comes from HomeBuilding.limits
    assert (level.cap(2016), level.cap(2033), level.worker_max, level.table_food_max) == (24, 4, 21, 7200)
    assert HomeLevel.find(1).cap(2033) == 0 and level.cap(HomeBuilding.find(1001)) == 1
    tannery = HomeBuilding.find(2007)
    assert (tannery.cn, tannery.queues, tannery.job, tannery.labor_types, tannery.limits) == \
        ('制革台', 4, 3004, (2, 10), ((1, 1), (25, 1)))
    assert HomeLevel.find(25).cap(tannery) == 2


def test_labour():
    farming = HomeLaborType.find(5)
    assert (farming.cn, farming.effects) == ('耕作', ('SeedRecycle', 'SeedHarvest'))
    best = HomeLaborEfficiency.find(100)
    assert (best.score, best.time_reduct, best.seed_harvest, best.accessory_time_reduct) == (100, 9000, 2000, 8000)
    assert HomeLaborJob.find(2001).satiety == (576, 1) and HomeLaborJob.find(2001).cn == '林果园'
    kibo = KiboSpecies.find(500004)
    assert kibo.labour[0].score == (15, 30) and kibo.labour[0].score_upper == (21, 40)
    assert (kibo.talents[0], kibo.satiety, kibo.feed_speed) == ((200503, 1, 3), 100, 50)
    talent = HomeTalent.find(10020310)
    assert (talent.cn, talent.group, talent.level, talent.labor_type, talent.buff_params) == \
        ('浇水先锋', 100203, 1, 6, '300')


def test_prices_shop_forging_ranch():
    assert HomeSellPrice.find(10310011).price == 37
    seeds = [g for g in HomeShopGoods.instances.values() if g.shop == 200001]
    assert len(seeds) == 19
    pack = HomeShopGoods.find(2010102)
    # 10 seeds for 10 闪亮的硬币, 25 packs a day, refreshed at 04:00, from 星识等级 5
    assert (pack.item, pack.cost, pack.limit, pack.refresh, pack.player_level) == \
        (('common_item', 310001, 10), ('currency', 103, 10), 25, (4, '040000'), 5)
    assert Currency.find(103).icon == 'UI/Icon/Currency/tex_icon_currency_home_01.png'
    forging = HomeForging.find(4)
    assert forging.cn == '苍雷之卫' and ('currency', 705, 400) in forging.materials and forging.choices
    eggs = HomeRanchDrop.find(10001)
    assert (eggs.cn, eggs.min, eggs.drop_time) == ('新鲜的蛋', 3, 1800) and eggs.species
    assert HomeTechnology.find(1002401).player_level == 35


def test_building_recipes():
    recipes = list(HomeBuildingRecipe.instances.values())
    assert sum(r.tab == '301' for r in recipes) == 32 and sum(r.tab == '303' for r in recipes) == 18
    field = HomeBuildingRecipe.find(710028)
    # 旱田 at the 工作台: 尘石 x100, 纤维 x10, one level of the 旱田 group
    assert (field.cn, field.building, field.materials) == \
        ('旱田', 2016, (('common_item', 301000, 100), ('common_item', 317001, 10)))
    assert field.level in HomeBuilding.find(2016).levels and Item.find(301000).cn == '尘石'
    # Unlocked by a technology, by the player level, or by a story step
    furnace = HomeBuildingRecipe.find(710010)
    assert (furnace.unlock, furnace.technology) == ('11012#11010#1', 1101001)
    assert HomeTechnology.find(1101001).cn == '基础工业II'
    assert (HomeBuildingRecipe.find(710000).player_level, HomeBuildingRecipe.find(710001).technology) == (1, 0)


def test_product_unlocks():
    normal = HomeProduct.find(501001)
    blue = HomeProduct.find(501004)
    gold = HomeProduct.find(501009)
    assert (normal.unlock, normal.player_level, normal.technology) == ('2004#1', 1, 0)
    assert (blue.unlock, blue.technology) == ('11012#33020#1', 3302001)
    assert HomeTechnology.find(blue.technology).player_level == 20
    assert (gold.unlock, gold.technology) == ('11012#39060#1', 3906001)
    assert HomeTechnology.find(gold.technology).player_level == 60
    assert normal.is_quick_product and not blue.is_quick_product and not gold.is_quick_product
    assert HomeBuilding.find(11001).pixel_icon_file.startswith('assets/home/icons/')
