from alasio.testing.screenshot import image

from tasks.home.home import Home
from tasks.home.ranch import (
    RanchKibo, RanchRecord, kibo_value, order_sizes, plan_ranch, ranch_goods, ranch_wants, species_products,
    tile_species)
from tasks.kibo.keywords import KiboSpecies

PARTS = ('common_item', 302017)
CORE = ('common_item', 302028)
FLUID = ('common_item', 302011)
FUR = ('common_item', 302012)
MILK = ('common_item', 308010)


def species(name):
    return next(s.id for s in KiboSpecies.instances.values() if s.cn == name)


def kibo(name, box=0):
    return RanchKibo(species(name), box, (0, 0))


class TestData:
    def test_products(self):
        # 秋日守望者 (机偶族) makes 磨损部件 and 恒定核心, one every 12 minutes each
        products = species_products()[species('秋日守望者')]
        assert set(products) == {PARTS, CORE}
        assert round(products[PARTS]) == 120
        # 加多利: 兽灵之角, 细密软绒 and milk
        assert MILK in species_products()[species('加多利')]
        assert PARTS in ranch_goods() and order_sizes()[PARTS] > 0

    def test_wants(self):
        # Planner short of 星质原液, the board read 118 磨损部件 (an order asks up to order_sizes()), milk never read
        wants = ranch_wants({FLUID: 213}, {PARTS: 15}, {PARTS: 118, FUR: 12404})
        assert wants[FLUID] == 213
        assert wants[PARTS] == 15 + order_sizes()[PARTS] - 118
        assert FUR not in wants and MILK not in wants


class TestPlan:
    def test_fill(self):
        wants = {PARTS: 64, FLUID: 781, ('common_item', 302026): 289}
        candidates = [kibo('秋日守望者'), kibo('加多利'), kibo('水灵偶'), kibo('叶冠驼'), kibo('目绒兔')]
        plan = plan_ranch(wants, [], candidates, free=18)
        names = [k.name for k in plan.add]
        # one kibo of each wanted good, nothing for the goods nobody wants
        assert '秋日守望者' in names and '水灵偶' in names and '加多利' not in names
        assert len([n for n in names if n in ('叶冠驼', '目绒兔')]) == 1
        assert not plan.left and not plan.remove

    def test_covered(self):
        # a 机偶族 kibo on the ranch already makes the parts
        plan = plan_ranch({PARTS: 64}, [kibo('秋日守望者')], [kibo('暗夜守望者')], free=5)
        assert plan.add == []

    def test_full_swap(self):
        # no free place: the kibo APC put there that makes nothing wanted makes way, the owner's stays
        mine = kibo('加多利')
        owner = kibo('火花雀')
        plan = plan_ranch({PARTS: 64}, [owner, mine], [kibo('秋日守望者')], free=0, mine=[mine.species])
        assert plan.remove == [mine] and [k.name for k in plan.add] == ['秋日守望者']
        plan = plan_ranch({PARTS: 64}, [owner, mine], [kibo('秋日守望者')], free=0, mine=[])
        assert plan.remove == [] and plan.add == []

    def test_value(self):
        assert kibo_value(species('秋日守望者'), {PARTS: 50}) == 50
        assert kibo_value(species('加多利'), {PARTS: 50}) == 0

    def test_record_due(self, tmp_path):
        from module.config.config import Config
        record = RanchRecord(Config('template', task='Home'))
        assert not record.due({}, 18)
        assert record.due({PARTS: 50}, 18)
        record.wants = RanchRecord.signature({PARTS: 50})
        record.day = '2000-01-01'
        assert record.due({PARTS: 50}, 18)
        assert not record.due({PARTS: 50}, 0)
        # other goods wanted: at once
        assert record.due({FLUID: 50}, 0)


class TestPage:
    @image('home/ranch_manage.webp')
    def test_grid(self, main: Home):
        assert main.ranch_pool() == (12, 30)
        # the 加多利 on the ranch, the 苗鸡 and the 火花雀 free
        assert species('加多利') in tile_species(main.device.image, 263, 192, species_products())
        assert species('苗鸡') in tile_species(main.device.image, 71, 192, species_products())
        main.ranch_wanted = {('common_item', 302020): 100}
        on_ranch, free = main.ranch_tiles('top', [species('火花雀'), species('苗鸡'), species('加多利')])
        assert (((263, 192), species('加多利')) in on_ranch)
        assert ((359, 386), species('火花雀')) in free
        # the tagged ones (骑乘小队, 解谜小队, 派驻中) are never free
        assert all(tile[1] != 289 or tile[0] != 71 for tile, _ in free)

    @image('home/ranch_card.webp')
    def test_card(self, main: Home):
        assert main.ranch_card().cn == '火花雀'
        assert main.ranch_pool() == (13, 30)
