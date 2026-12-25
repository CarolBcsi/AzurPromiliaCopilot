from random import Random
from types import SimpleNamespace

import pytest

from tasks.bag.keywords import GiftBox
from tasks.bag.plan import (
    EGG_GOAL, EGG_OPENED, EGG_OWNED, EGG_UNREAD, EGG_WILD, Want, egg_wants, kibo_wants, open_all, plan_crafted,
    plan_opened, plan_stock, plan_wants, serve, stock_boxes)
from tasks.codex.record import CodexRecord
from tasks.grow.keywords import RuneRecipe
from tasks.kibo_planner.model import KiboBillRow, KiboGoal, KiboPlan
from tasks.planner.model import Need, Plan, allocate

HIGH = GiftBox.find(1520003)  # 高级星赐启辉礼盒: one 辉 rune of 14
SPECIAL = GiftBox.find(1520004)  # 特级星赐启辉礼盒: one 耀 rune
ESSENCE = GiftBox.find(1520013)  # 清光灵粹礼盒: 1 幻彩 / 2 / 5 / 10 / 20 普通的灵粹
ECHO = GiftBox.find(2300000)  # 曦光回响礼盒
EGGS = GiftBox.find(1600050)  # 恒光之蛋·自选
FRUIT = GiftBox.find(1799901)  # 源金果
FRIEND = GiftBox.find(1520902)  # 旅伴邀约·星冕: a character
GEAR = GiftBox.find(1520011)  # 基础装备礼包: all five
MERCHANT = GiftBox.find(1520101)  # 行商礼包
MEMORY = GiftBox.find(1810001)  # 未开封的平凡记忆


def rune(ident):
    return 'common_item', ident


def test_kinds():
    assert {b.kind for b in (HIGH, SPECIAL, ESSENCE, ECHO, EGGS, FRUIT, FRIEND)} == {'select'}
    assert GEAR.kind == 'fixed'
    assert MERCHANT.kind == 'random'
    assert MEMORY.kind == 'random'
    assert HIGH.in_bag and FRUIT.sub_tab == 32 and not GiftBox.find(9001).in_bag


def test_open_all_skips_select():
    choices = open_all({HIGH: 3, GEAR: 2, MERCHANT: 1, MEMORY: 0})
    assert {(c.box, c.count, c.item) for c in choices} == {(GEAR, 2, None), (MERCHANT, 1, None)}


def test_bag_first_then_box():
    # 雾月之心·辉 1532011: one owned, three wanted -> two boxes
    wants = [Want(rune(1532011), 1, 'A star'), Want(rune(1532011), 1, 'B star'), Want(rune(1532011), 1, 'C star')]
    choices, crafts, rest = serve(wants, {rune(1532011): 1}, {HIGH: 5})
    assert [(c.box, c.count, c.item, c.amount, c.owners) for c in choices] == [
        (HIGH, 2, rune(1532011), 2, ['B star', 'C star'])]
    assert crafts == {} and rest == {}


def test_make_from_spare_runes_before_box():
    # 嘹亮的胜利·辉 1532001 = 6 嘹亮的胜利·烁 1531001: spare 烁 make it, no box opened
    choices, crafts, rest = serve([Want(rune(1532001), 3, 'A star')], {rune(1532001): 1, rune(1531001): 13},
                                  {HIGH: 5})
    assert choices == [] and crafts == {rune(1532001): 2} and rest == {}


def test_make_only_what_the_bag_shows():
    # 星赐合成 opens from the rune's own cell: a rune the bag does not hold comes from a box
    choices, crafts, rest = serve([Want(rune(1532001), 1, 'A star')], {rune(1531001): 13}, {HIGH: 5})
    assert crafts == {} and [(c.item, c.count) for c in choices] == [(rune(1532001), 1)]


def test_spare_means_after_every_direct_need():
    # The 烁 are wanted as they are by B: A's 辉 comes from a box
    wants = [Want(rune(1532001), 2, 'A star'), Want(rune(1531001), 6, 'B star')]
    choices, crafts, rest = serve(wants, {rune(1532001): 1, rune(1531001): 6}, {HIGH: 5})
    assert crafts == {}
    assert [(c.item, c.count) for c in choices] == [(rune(1532001), 1)]


def test_make_from_lower_tiers_recursively():
    # 1532001 = 6 x 1531001, 1531001 = 5 x 1530002
    stock = {rune(1532001): 1, rune(1531001): 1, rune(1530002): 25}
    choices, crafts, rest = serve([Want(rune(1532001), 2, 'A star')], stock, {})
    assert crafts == {rune(1531001): 5, rune(1532001): 1} and rest == {}


def test_short_when_nothing_gives_it():
    # 猩红魅影·耀 1533013: in no 特级 box, made of 8 首领 runes the bag does not have
    choices, crafts, rest = serve([Want(rune(1533013), 1, 'A star')], {}, {SPECIAL: 3, HIGH: 3})
    assert choices == [] and rest == {rune(1533013): 1}


def test_boxes_run_out_in_want_order():
    wants = [Want(rune(1532011), 1, 'A star'), Want(rune(1532013), 1, 'B star'), Want(rune(1532014), 1, 'C star')]
    choices, _, rest = serve(wants, {}, {HIGH: 2})
    assert [c.item for c in choices] == [rune(1532011), rune(1532013)]
    assert rest == {rune(1532014): 1}


def test_essence_box_amounts():
    # 2 灵粹 1600034 a box: 5 wanted -> 3 boxes, the one over is kept for the next want
    wants = [Want(rune(1600034), 5, 'A gear'), Want(rune(1600034), 1, 'B gear')]
    choices, _, rest = serve(wants, {}, {ESSENCE: 10})
    assert [(c.count, c.amount, c.owners) for c in choices] == [(3, 6, ['A gear'])]
    assert rest == {}


def test_no_want_no_open():
    # Boxes without a want of their contents stay closed, a character box above all
    choices, crafts, rest = serve([Want(('currency', 2), 1000, 'A gear')], {}, {HIGH: 3, FRIEND: 1, ECHO: 2})
    assert choices == [] and crafts == {}


def test_kibo_wants():
    goal = KiboGoal(goal_id='g', pillar=1, kind='combat_build', species_id=500058, species_name='焰翎龙',
                    owner='末音', needs={rune(2200011): 3, ('exp', 'kibo'): 1000}, dna_ids=(533003,))
    done = KiboGoal(goal_id='d', pillar=2, kind='codex', species_id=1, species_name='x', owner='', done_count=1,
                    needs={rune(2200016): 1})
    kplan = KiboPlan(goals=[goal, done], rows=[
        KiboBillRow(item=rune(2200011), have=1, need=3, short=2),
        KiboBillRow(item=('exp', 'kibo'), have=0, need=1000, short=1000),
        KiboBillRow(item=rune(2200016), have=0, need=1, short=1)], egg_priority={50001001: 12.0})
    wants = kibo_wants(kplan)
    from tasks.kibo.keywords import KiboDna
    fruit = KiboDna.instances[533003].fruit_item
    assert [(w.item, w.amount) for w in wants] == [
        (rune(2200011), 2), (('exp', 'kibo'), 1000), (rune(fruit), 1)]
    choices, _, _ = serve(wants, {}, {ECHO: 5, EGGS: 1, FRUIT: 1})
    assert [(c.box, c.item, c.count) for c in choices] == [
        (ECHO, rune(2200011), 2), (FRUIT, rune(fruit), 1)]


class TestSelectEgg:
    """恒光之蛋·自选, a choice for good: 柯瑞夏 and three more are bosses or camps, the others hatch from other eggs
    too: 玉鳞玄龙 500871 and 鹰嘴兽 500054 within six hatches from one a shop sells"""
    RARE, HAWK = 50001001, 50001010

    @staticmethod
    def codex(collected=()):
        record = CodexRecord(SimpleNamespace(load=dict))
        record.update(collected)
        return record

    @staticmethod
    def goal(pillar=0, kind='combat_build', species=500054, **kwargs):
        return KiboPlan(goals=[KiboGoal(goal_id='g', pillar=pillar, kind=kind, species_id=species, species_name='x',
                                        owner='', **kwargs)])

    def eggs(self, collected=(), opened=(), kplan=None):
        wants, left = egg_wants(self.codex(collected), opened, kplan)
        assert all(w.item[0] == 'pet_egg' and w.amount == 1 for w in wants)
        # Each of the eleven is either wanted or has its reason
        assert len(wants) + sum(map(len, left.values())) == len(EGGS.contents)
        return [w.item[1] for w in wants], left

    def test_no_goal(self):
        eggs, left = self.eggs()
        assert eggs == []
        assert set(left[EGG_WILD]) == {'柯瑞夏', '阿玛尔蒂亚', '星云伊欧', '绒心布里尼'}
        assert len(left[EGG_GOAL]) == 7 and {'玉鳞玄龙', '鹰嘴兽'} < set(left[EGG_GOAL])

    @pytest.mark.parametrize('kind', ['combat_build', 'labour_build'])
    def test_goal_of_the_player(self, kind):
        plan = self.goal(kind=kind)
        assert self.eggs(kplan=plan)[0] == [self.HAWK]
        # Two boxes: one is opened, one stays closed
        choices, _, _ = serve(egg_wants(self.codex(), (), plan)[0], {}, {EGGS: 2})
        assert [(c.item, c.count) for c in choices] == [(('pet_egg', self.HAWK), 1)]
        # The rarest first
        plan.goals += self.goal(kind=kind, species=500871).goals
        assert self.eggs(kplan=plan)[0] == [self.RARE, self.HAWK]
        # Not one that was owned, or that a box was opened for
        eggs, left = self.eggs(kplan=plan, collected=[500054], opened={self.RARE})
        assert eggs == [] and left[EGG_OWNED] == ['鹰嘴兽'] and left[EGG_OPENED] == ['玉鳞玄龙']

    def test_card_not_read(self):
        # The codex was read just now, without the card of the one: it may be owned
        codex = self.codex()
        codex.read = {500871}
        plan = self.goal()
        plan.goals += self.goal(species=500871).goals
        wants, left = egg_wants(codex, (), plan)
        assert [w.item[1] for w in wants] == [self.RARE] and left[EGG_UNREAD] == ['鹰嘴兽']

    @pytest.mark.parametrize('kwargs', [
        dict(kind='codex'), dict(pillar=1), dict(pillar=2, kind='codex'), dict(pillar=3, kind='labour_build'),
        dict(done_count=1), dict(species=500537)])
    def test_no_goal_of_the_player(self, kwargs):
        # For the codex, by the automatic plan, done; 柯瑞夏 is a boss, goal or not
        assert self.eggs(kplan=self.goal(**kwargs))[0] == []

    def test_no_other_way(self, monkeypatch):
        # None today: such a one needs no goal and comes before those that do
        from tasks.kibo_planner import catalog
        source = catalog.select_egg_source
        monkeypatch.setattr(catalog, 'select_egg_source', lambda ident: '' if ident == 500079 else source(ident))
        assert self.eggs()[0] == [50001009]
        assert self.eggs(kplan=self.goal(species=500871))[0] == [50001009, self.RARE]


def test_plan_updates():
    stock = {('common_item', 1520003): 25, rune(1531004): 37, ('currency', 2): 100}
    assert stock_boxes(stock) == {HIGH: 25}
    assert ('common_item', 1520003) not in plan_stock(stock)
    choices, _, _ = serve([Want(rune(1532011), 2, 'A')], plan_stock(stock), stock_boxes(stock))
    needs = [Need(item=rune(n), amount=amount, owner='A', part='star') for n, amount in ((1532011, 3), (1532004, 2))]
    plan = Plan(needs=allocate(needs, stock), stock=stock)
    plan_opened(plan, choices[0])
    assert stock[('common_item', 1520003)] == 23 and stock[rune(1532011)] == 2
    plan_crafted(plan, rune(1532004), 6)
    assert stock[rune(1531004)] == 1 and stock[rune(1532004)] == 6
    # What is there now is no longer short
    assert plan.shortfall() == {rune(1532011): 1}


def test_no_box_for_what_was_farmed():
    # BagBox again on the same plan, after claims of Dungeon: 2 of 3 runes were farmed
    plan = Plan(needs=allocate([Need(item=rune(1532011), amount=3, owner='A', part='star')], {}))
    plan.take(rune(1532011), 2)
    choices, _, _ = serve(plan_wants(plan), plan_stock(plan.stock), {HIGH: 25})
    assert [(c.item, c.count) for c in choices] == [(rune(1532011), 1)]
    plan.take(rune(1532011), 2)
    assert serve(plan_wants(plan), plan_stock(plan.stock), {HIGH: 25}) == ([], {}, {})


def test_want_without_boxes():
    # It ranks after someone who was not read: the bag and runes made of others, no box
    want = Want(rune(1532001), 2, 'A star', boxes=False)
    stock = {rune(1532001): 1, rune(1531001): 13}
    assert serve([want], stock, {HIGH: 5}) == ([], {rune(1532001): 1}, {})
    assert serve([want], {rune(1532001): 1}, {HIGH: 5}) == ([], {}, {rune(1532001): 1})
    # The smaller ones it needs itself are not used up for one before it. That one is not taken from a box in place of
    # it: without the want after it no box would be opened
    before, after = Want(rune(1532001), 2, 'A star'), Want(rune(1531001), 13, 'B star', boxes=False)
    assert serve([before], stock, {HIGH: 5}) == ([], {rune(1532001): 1}, {})
    assert serve([before, after], stock, {HIGH: 5}) == ([], {}, {rune(1532001): 1})
    # A box that is opened anyway stays
    before.amount = 4
    alone, _, _ = serve([before], stock, {HIGH: 5})
    choices, crafts, rest = serve([before, after], stock, {HIGH: 5})
    assert choices == alone and [(c.item, c.count) for c in choices] == [(rune(1532001), 1)]
    assert not crafts and rest == {rune(1532001): 2}


@pytest.mark.parametrize('craft', [True, False])
def test_want_without_boxes_opens_none(craft):
    # Whatever the bag and the wants are: with the wants no box may be opened for, no more boxes than without them
    random, some = Random(1), 0
    recipes = sorted(RuneRecipe.instances)
    select = [box for box in GiftBox.instances.values() if box.kind == 'select']
    for _ in range(500):
        pool = [ident for one in random.sample(recipes, 3)
                for ident in (one, *(small for _, small, _ in RuneRecipe.find(one).materials))]
        stock = {rune(ident): random.randrange(12) for ident in pool}
        boxes = {box: random.randrange(5) for box in select}
        wants = [Want(rune(random.choice(pool)), random.randint(1, 6), str(n), boxes=random.random() < 0.6)
                 for n in range(8)]
        opened = {(c.box, c.item): c.count for c in serve(wants, stock, boxes, craft)[0]}
        alone = {(c.box, c.item): c.count for c in serve([w for w in wants if w.boxes], stock, boxes, craft)[0]}
        assert all(count <= alone.get(key, 0) for key, count in opened.items())
        some += bool(opened)
    assert some > 100


def test_no_craft_takes_boxes():
    stock = {rune(1532001): 1, rune(1531001): 13}
    choices, crafts, rest = serve([Want(rune(1532001), 2, 'A star')], stock, {HIGH: 5}, craft=False)
    assert crafts == {} and [(c.item, c.count) for c in choices] == [(rune(1532001), 1)]
