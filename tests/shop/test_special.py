from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image

from assets.codex.shop.asset import SHOP_BUY, SHOP_COST_SHELL, SHOP_SHELL
from module.config.config import Config
from module.exception import GameNotRunningError
from tasks.base.page import page_codex_shop, page_main
from tasks.kibo_planner.model import KiboBillRow, KiboGoal, KiboPlan
from tasks.map.keywords import WorldInteraction_1011
from tasks.planner.model import UNI, Need, Plan
from tasks.shop import growth
from tasks.shop.keywords import Shop_130100, ShopGoods
from tasks.shop.special import SPECIAL_GRID, SPECIAL_PANEL, SpecialExchange
from tasks.shop.ui import ShopCard
from tests.sim import SimDevice

GOODS = Shop_130100.goods
BEAVER = ShopGoods.find(1301006)
WOLF = ShopGoods.find(1301005)


def center(button):
    x1, y1, x2, y2 = button.button
    return (x1 + x2) // 2, (y1 + y2) // 2


def cards(main):
    return [(c.goods.id, c.left, c.price) for c in main.shop_cards(SPECIAL_GRID, GOODS)]


class TestRows:
    @image('codex/chief_rows.webp')
    def test_row(self, main: SpecialExchange):
        # next to the 村长 on his porch: the rows 特殊兑换 and 村长 (talk) right of the character
        assert main.ui_get_current_page() == page_main
        x, y = center(main.interact_row(WorldInteraction_1011))
        assert 760 <= x <= 900 and 325 <= y <= 355

    @image('codex/shop_top.webp')
    def test_no_row_in_shop(self, main: SpecialExchange):
        assert main.interact_row(WorldInteraction_1011) is None


class TestGrid:
    @image('codex/shop_top.webp')
    def test_top(self, main: SpecialExchange):
        assert main.ui_get_current_page() == page_codex_shop
        assert main.special_shells() == 223
        # the lore books and 斗技大会规则 (permanent 1), the first eggs (weekly 2); the third row is cut.
        # 萨满的手札·关于元素如何使世界运转 is cut to 萨满的手札·关 / 于... on two lines, too short to tell
        assert cards(main) == [(1301001, 1, 15), (1301003, 1, 15),
                               (1301004, 1, 15), (1301005, 2, 75), (1301006, 2, 75)]

    @image('codex/shop_scrolled.webp')
    def test_scrolled(self, main: SpecialExchange):
        # 焰哞哞蛋 reads 焰哞哗蛋, the 回响 are weekly 8 for 10
        found = cards(main)
        assert (1301007, 2, 75) in found and (1301008, 2, 75) in found
        assert (1301011, 8, 10) in found and (1301012, 8, 10) in found and (1301010, 8, 10) in found


class TestPanel:
    @image('codex/shop_panel.webp')
    def test_panel(self, main: SpecialExchange):
        # 河狸仔蛋 selected, x1 for 75 精致的贝壳
        assert main.appear(SHOP_BUY) and main.appear(SHOP_COST_SHELL)
        assert main.shop_dialog_goods(SPECIAL_PANEL, GOODS) == BEAVER
        assert SPECIAL_PANEL.quantity.ocr_single_line(main.device.image) == 1
        assert main.shop_dialog_price(SPECIAL_PANEL) == 75

    @image('codex/shop_top.webp')
    def test_no_panel(self, main: SpecialExchange):
        assert not main.appear(SHOP_BUY)

    @image('freebies/codex.webp')
    def test_not_shop(self, main: SpecialExchange):
        assert not main.ui_page_appear(page_codex_shop)
        assert not main.appear(SHOP_SHELL)


# The purchases left on the page of 12-21, the last shells: 103 of them. Everything permanent before the 灵粹 is sold
LEFT = {goods.id: 0 for goods in GOODS} | {
    1301005: 2, 1301006: 2, 1301007: 2, 1301008: 2, 1301009: 8, 1301010: 8, 1301011: 8, 1301012: 8, 1301019: 10,
    1301020: 15, 1301022: 25, 1301025: 50, 1301024: 15} | {goods.id: -1 for goods in GOODS if goods.limit < 0}
COMMON, BRIGHT = ('common_item', 1600031), ('common_item', 1600034)
WOLF_ECHO, FOX_ECHO = ('common_item', 2200003), ('common_item', 2200053)


def growth_plan(full=True):
    """What the characters lacked of it five days later"""
    needs = [(COMMON, 1), (UNI, 90000), (BRIGHT, 12), (('common_item', 1), 3), (COMMON, 14),
             (('common_item', 1600033), 7), (BRIGHT, 14)]
    return Plan(needs=[Need(item=item, amount=n, owner='', part='gear', short=n) for item, n in needs],
                stock_full=full)


def kibo_plan(wolf=0, goals=((500220, 'combat_build'),)):
    rows = {FOX_ECHO: 0, WOLF_ECHO: wolf, ('common_item', 2200034): 18}
    goals = [KiboGoal(goal_id=str(species), pillar=1, kind=kind, species_id=species, species_name='', owner='')
             for species, kind in goals]
    return KiboPlan(goals=goals, rows=[KiboBillRow(item=k, have=0, need=21, short=n) for k, n in rows.items()])


class TestPlanFirst:
    """The page of 12-21 again (SpecialExchange.PlanFirst)"""

    @pytest.fixture
    def trade(self, clock, monkeypatch):
        def run(plan=None, kibo=None, shells=103, first=True, keep=True, left=None, unseen=(), order=None, cut=None):
            main = SpecialExchange(Config('template'), device=SimDevice(clock))
            main.config.override(SpecialExchange_PlanFirst=first, SpecialExchange_KeepNext=keep)
            if order is not None:
                main.config.override(SpecialExchange_Filter=order)
            out = SimpleNamespace(bought={}, saved=[], called=[], scans=0)
            cards = {g: ShopCard(goods=g, button=None, left=(LEFT | (left or {}))[g.id], price=g.price)
                     for g in GOODS}

            def scan(*args, **kwargs):
                out.scans += 1
                return {g: card for g, card in cards.items() if out.scans > 1 or g.id not in unseen}

            def buy(grid, dialog, card, count, candidates, receipt=None):
                if len(out.bought) == cut:
                    raise GameNotRunningError('Cloud session terminated')
                out.bought[card.goods.id] = count
                return count
            patches = dict(
                special_open=lambda: True, special_shells=lambda: shells, ui_goto=lambda page: None, shop_scan=scan,
                shop_find=lambda grid, goods, candidates, forward=False: cards[goods], shop_buy=buy)
            for name, value in patches.items():
                monkeypatch.setattr(main, name, value)
            week = SimpleNamespace(update=lambda: None, add=lambda n: None)
            monkeypatch.setattr(main.config, 'KiboEggWeek', week, raising=False)
            monkeypatch.setattr(main.config, 'task_call', lambda task, force_call=True: out.called.append(task))
            monkeypatch.setattr(growth, 'plan_load', lambda config: plan)
            monkeypatch.setattr(growth, 'plan_save', lambda config, plan: out.saved.append(plan))
            monkeypatch.setattr(growth, 'kibo_plan_load', lambda config: kibo or KiboPlan())
            monkeypatch.setattr(growth, 'grow_wanted', lambda config, drops: True)
            assert main.special_trade() == sum(out.bought.values())
            return out
        return run

    def test_as_it_was(self, trade):
        # What it bought then: the 回响 of two kibo nobody raised
        then = {1301009: 8, 1301010: 2, 1301025: 1}
        assert trade(growth_plan(), kibo_plan(), first=False, keep=False).bought == then
        # The same without any plan
        assert trade(keep=False).bought == then

    def test_the_plan_decides(self, trade):
        out = trade(growth_plan(), kibo_plan())
        # 普通的灵粹 1, then 萦光的灵粹 for the 12: two for 80, then what 20 shells still pay of the 14 普通的灵粹
        assert out.bought == {1301025: 7, 1301019: 2}
        # Dungeon does not farm it again
        assert [need.short for need in out.saved[0].needs] == [0, 90000, 10, 3, 1, 7, 14]
        assert set(out.called) == {'Grow'}

    def test_cut_off(self, trade):
        """What was bought before the connection broke is counted, the repeated run does not buy it for the same need"""
        plan = growth_plan()
        with pytest.raises(GameNotRunningError):
            trade(plan, kibo_plan(), cut=1)
        # 7 times two 普通的灵粹 came first, for the needs of 1 and 14
        assert [need.short for need in plan.needs if need.item in (COMMON, BRIGHT)] == [0, 12, 1, 14]
        # The one still short, and the purchases of 萦光的灵粹 that the connection cost
        again = trade(plan, kibo_plan(), shells=100, left={1301025: 43}).bought
        assert again[1301025] == 1 and again[1301019] == 2

    def test_echoes_the_kibo_lacks(self, trade):
        # 小雪狼 is raised and lacks 5: they have the place of their class, 灵粹 the characters do not lack come after
        out = trade(kibo=kibo_plan(wolf=5))
        assert out.bought[1301009] == 5 and 1301010 not in out.bought and 1301011 not in out.bought
        assert out.bought[1301019] == 1 and not out.saved
        # 11 are more than one week sells: 30 shells stay for the next one
        assert trade(kibo=kibo_plan(wolf=11), shells=120).bought == {1301009: 8, 1301022: 1, 1301025: 1}
        # What the characters lack does not wait for them: 40 do not pay 萦光的灵粹 after 普通的灵粹
        assert trade(growth_plan(), kibo_plan(wolf=20), shells=40).bought == {1301025: 8, 1301020: 1}

    def test_the_rest_at_the_end(self, trade):
        # Everything else sold out: other 回响 with what is over
        left = {goods.id: 0 for goods in GOODS if goods.id not in range(1301009, 1301013)}
        assert trade(growth_plan(), kibo_plan(), left=left).bought == {1301009: 8, 1301010: 2}
        # Not from what is kept: 小雪狼 lacks 8 more after the 8 of this week
        assert trade(growth_plan(), kibo_plan(wolf=16), left=left, shells=175).bought == {1301009: 8, 1301010: 1}

    def test_not_known(self, trade):
        then = {1301009: 8, 1301010: 2, 1301025: 1}
        # A bag not read to its end counts nothing; a kibo plan with a kibo not read, or none that is raised
        for kibo in (kibo_plan(goals=((500220, 'combat_build'), (0, 'combat_build'))),
                     kibo_plan(goals=((500220, 'codex'),))):
            assert trade(growth_plan(full=False), kibo, keep=False).bought == then

    @pytest.mark.parametrize('order, bought', [
        # 灵粹 taken out: the eggs, as without the setting
        (('gacha', 'runes', 'gear', 'eggs'), 4), ((), 0), (('gacha',), 0)])
    def test_classes_the_player_took_out(self, trade, order, bought):
        out = trade(growth_plan(), kibo_plan(), shells=300, order=order)
        assert out.bought == trade(growth_plan(), kibo_plan(), shells=300, order=order, first=False).bought
        assert sum(out.bought.values()) == bought and not out.saved

    def test_needed_goods_not_seen(self, trade):
        # A permanent good of the plan the scan did not see: a second look before the shells go elsewhere
        out = trade(growth_plan(), kibo_plan(), unseen=(1301019, 1301025))
        assert out.scans == 2 and out.bought == {1301025: 7, 1301019: 2}
