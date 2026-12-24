"""
"Not read" is not "needs nothing" and not "has none": a select box cannot be closed again.
"""
import time
from types import SimpleNamespace

import pytest

from module.config.config import Config
from tasks.bag import bag as B
from tasks.bag import plan as plan_module
from tasks.bag.bag import BagBox
from tasks.bag.keywords import GiftBox
from tasks.bag.plan import HELD_BAG, Choice, Want, held_text, picks_without_crafts
from tasks.item.keywords import Item
from tasks.kibo_planner import model as kibo_model
from tasks.kibo_planner.model import KiboBillRow, KiboGoal, KiboPlan
from tasks.planner.model import CharacterState, GearState, Need, Plan, StarState, Targets
from tests.sim import SimDevice

HIGH = GiftBox.find(1520003)  # 高级星赐启辉礼盒: one 辉 rune of 14
ESSENCE = GiftBox.find(1520013)  # 清光灵粹礼盒: 灵粹, what gear is raised with
ECHO = GiftBox.find(2300000)  # 曦光回响礼盒
EGGS = GiftBox.find(1600050)  # 恒光之蛋·自选
RUNE = 'common_item', 1532011
BOAR, SMALL = ('common_item', 1532020), ('common_item', 1531015)  # 铁鬃统御·辉, made from 6 铁鬃统御·烁
KIBO_ITEM = tuple(ECHO.contents[0][:2])
GEAR = (GearState(slot=1, gear=1372111, level=0),)
UNREAD = tuple(GearState(slot=slot, gear=0) for slot in range(1, 6))
STAR = StarState(rank=7, slotted=(False,) * 5)
DAYS = ['2026-12-23', '2026-12-24', '2026-12-25']


def member(name, gear=GEAR, star=STAR):
    return CharacterState(name=name, level=60, exp=0, gear=gear, star=star)


class TestUnread:
    @pytest.fixture
    def main(self, monkeypatch):
        """The squad 莉莉, 源千代, 兰香子 comes after the plan, then the kibo plan lacks one 回响; the bag is empty"""
        main = BagBox(Config('template'), device=SimDevice())
        main.members = {name: member(name) for name in ('莉莉', '源千代', '兰香子')}
        main.bag, main.bag_full, main.looked, main.lines = {}, True, [], []

        def bag_scan(items):
            main.looked.append({item.id for item in items})
            return {item: main.bag[item.id] for item in items if item.id in main.bag}, main.bag_full
        monkeypatch.setattr(B, 'ConfigFile', lambda config, name: SimpleNamespace(
            load=lambda: {'planned': [list(main.members)]}))
        goal = KiboGoal(goal_id='g', pillar=1, kind='battle', species_id=500185, species_name='拱拱', owner='末音',
                        needs={KIBO_ITEM: 1})
        kibo = KiboPlan(time=int(time.time()), goals=[goal],
                        rows=[KiboBillRow(item=KIBO_ITEM, have=0, need=1, short=1)])
        monkeypatch.setattr(kibo_model, 'kibo_plan_load', lambda config: kibo)
        monkeypatch.setattr(main, 'planner_find_character',
                            lambda name, rows, reset_scroll: (main.members[name], False))
        monkeypatch.setattr(main, 'bag_scan', bag_scan)
        for name in ('character_enter', 'ui_ensure', 'wait_until_stable'):
            monkeypatch.setattr(main, name, lambda *args, **kwargs: None)
        monkeypatch.setattr(B.BAG_SUB_TAB, 'set', lambda state, main=None: True)
        monkeypatch.setattr(B.BAG_LIST, 'drag_to_start', lambda main: None)
        monkeypatch.setattr(B.logger, 'warning', main.lines.append)
        return main

    @staticmethod
    def plan(state=None, **kwargs):
        return Plan(player_level=60, characters=[state or member('末音')], targets=[Targets()],
                    needs=[Need(item=RUNE, amount=1, owner='末音', part='star')], **kwargs)

    @staticmethod
    def opened(choices):
        """Box -> who gets something out of it"""
        out = {}
        for choice in choices:
            out.setdefault(choice.box, set()).update(owner.split()[0] for owner in choice.owners)
        return out

    BOXES = {HIGH: 50, ESSENCE: 500, ECHO: 5}

    def test_all_read(self, main):
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        assert opened[ESSENCE] == {'莉莉', '源千代', '兰香子'} and '末音' in opened[HIGH] and opened[ECHO] == {'kibo'}
        assert not main.lines and not main.held

    def test_gear_of_a_member(self, main):
        main.members['源千代'] = member('源千代', gear=UNREAD)
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        # What ranks before it is served, nothing after it: its own 星赐, the next member, the kibo
        assert opened[ESSENCE] == {'莉莉'} and opened[HIGH] <= {'末音', '莉莉'} and ECHO not in opened
        assert len(main.lines) == 1 and '源千代' in main.lines[0]
        assert main.held == [('源千代', '装备')]

    def test_member_not_found(self, main):
        main.members['莉莉'] = None
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        assert opened == {HIGH: {'末音'}}
        assert len(main.lines) == 1 and '莉莉' in main.lines[0]
        assert main.held == [('莉莉', '')]

    def test_member_of_another_account(self, main):
        # TeamSet planned with a character this account does not have: nothing waits for it
        main.members['莉莉'] = None
        main.absent['莉莉'] = DAYS
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        assert opened[ESSENCE] == {'源千代', '兰香子'} and opened[ECHO] == {'kibo'}
        assert not main.lines and not main.held

    def test_star_of_a_member(self, main):
        main.members['莉莉'] = member('莉莉', star=None)
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        assert opened[HIGH] == {'末音'}
        assert opened[ESSENCE] == {'莉莉', '源千代', '兰香子'} and opened[ECHO] == {'kibo'}
        assert len(main.lines) == 1 and '莉莉' in main.lines[0]
        assert main.held == [('莉莉', '星赐')]

    # Gear of the plan before counts as not read: how old it is, nobody knows
    @pytest.mark.parametrize('plan, line, share', [
        (dict(unread={'末音': '武器'}), '末音 武器', 50),
        (dict(unread={'team row 2': ''}), '队员 2', 66),
        (dict(stock_full=False), '背包', 50),
        (dict(unread={'末音': '武器 手饰', '莉莉': ''}), '末音 武器 手饰 +1', 33)])
    def test_the_plan_itself(self, main, plan, line, share):
        assert main.select_plan(self.plan(**plan), self.BOXES) == ([], {})
        assert len(main.lines) == 1
        main.select_dashboard()
        held = main.config.SelectBoxHeld
        assert (held.Eta, held.Progress) == (line, share) and held.Value == held.Total - len(main.held)

    def test_star_in_the_plan(self, main):
        opened = self.opened(main.select_plan(self.plan(state=member('末音', star=None)), self.BOXES)[0])
        assert HIGH not in opened and ESSENCE in opened and ECHO in opened
        assert len(main.lines) == 1

    def test_look_before_a_box(self, main):
        # The Planner looks for the items of its own plan only: the 回响 is in the bag, no box for it
        main.bag = {KIBO_ITEM[1]: 1}
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        assert len(main.looked) == 1 and KIBO_ITEM[1] in main.looked[0] and RUNE[1] not in main.looked[0]
        assert ECHO not in opened and ESSENCE in opened

    def test_second_run_on_the_same_plan(self, main):
        # 7 萦光的灵粹 in the bag that the plan does not know. The first run opened boxes and counted what they gave
        item = tuple(ESSENCE.contents[1][:2])
        plan = self.plan(stock={item: 8})
        main.bag = {item[1]: 15}
        main.select_plan(plan, self.BOXES)
        assert item[1] in main.looked[0]

    def test_look_not_finished(self, main):
        main.bag_full = False
        assert self.opened(main.select_plan(self.plan(), self.BOXES)[0]) == {HIGH: {'末音'}}
        assert len(main.lines) == 1 and main.held == [(HELD_BAG, '')]

    @pytest.mark.parametrize('on, eggs', [(None, 2), (True, 2), (False, 0)])
    def test_eggs_left_to_the_player(self, main, monkeypatch, on, eggs):
        # None is the setting as it comes: by the plan, as before there was one
        kibo = kibo_model.kibo_plan_load(None)
        kibo.egg_priority = {50001002: 9.0, 50001010: 5.0, 50001009: 1.0}
        if on is not None:
            main.config.BagBox.SelectEgg = on
        choices, _ = main.select_plan(self.plan(), {**self.BOXES, EGGS: 2})
        assert [c.item[1] for c in choices if c.box == EGGS] == [50001002, 50001010][:eggs]
        # All else is opened as it was
        assert set(self.opened(choices)) - {EGGS} == set(self.BOXES)

    # 末音 needs two 铁鬃统御·辉, one is there and one can be made of the 6 smaller ones
    @pytest.mark.parametrize('boxes', [{}, {EGGS: 1}, {HIGH: 1}])
    @pytest.mark.parametrize('wants, unread, team, made', [
        ([], None, True, 1),
        # The next team needs the smaller ones itself
        ([6], None, True, 0), ([1], None, True, 0),
        # One of it was not read, or only its 星赐 was not: what it needs is not known
        ([], ('莉莉', ''), True, 0), ([], ('莉莉', '星赐'), True, 0),
        # It is not to be asked
        ([6], None, False, 1)])
    def test_runes_of_the_next_team(self, main, monkeypatch, boxes, wants, unread, team, made):
        def next_team_wants(plan):
            asked.append(plan)
            main.held.extend([unread] if unread else [])
            return [Want(SMALL, n, '莉莉 star (next team)') for n in wants], not unread or bool(unread[1])
        asked = []
        monkeypatch.setattr(main, 'next_team_wants', next_team_wants)
        main.config.BagBox.NextTeam = team
        main.bag = {SMALL[1]: 6}
        plan = Plan(player_level=60, characters=[member('末音')], targets=[Targets()], stock={BOAR: 1, SMALL: 6},
                    needs=[Need(item=BOAR, amount=2, owner='末音', part='star')])
        assert main.select_plan(plan, boxes)[1] == ({BOAR: made} if made else {})
        assert len(asked) == team

    def test_other_boxes_when_no_rune_is_made(self, main, monkeypatch):
        # The 星赐 of 莉莉 was not read: no rune is made, the 回响 of the kibo plan is taken from its box all the same
        def next_team_wants(plan):
            main.held.append(('莉莉', '星赐'))
            return [], True
        monkeypatch.setattr(main, 'next_team_wants', next_team_wants)
        plan = Plan(player_level=60, characters=[member('末音')], targets=[Targets()], stock={BOAR: 1, SMALL: 6},
                    needs=[Need(item=BOAR, amount=2, owner='末音', part='star')])
        choices, crafts = main.select_plan(plan, {ECHO: 5})
        assert self.opened(choices) == {ECHO: {'kibo'}} and not crafts

    def test_no_rune_from_a_bag_not_read(self, main):
        # The look for the wants of the next team ends early: the boxes of the current team stay, no rune is made
        main.bag_full = False
        plan = self.plan(stock={BOAR: 1, SMALL: 6})
        plan.needs.append(Need(item=BOAR, amount=2, owner='末音', part='star'))
        choices, crafts = main.select_plan(plan, self.BOXES)
        assert self.opened(choices) == {HIGH: {'末音'}} and not crafts and main.held == [(HELD_BAG, '')]

    def test_box_for_a_rune_not_made(self):
        # One box gives the rune, the other the smaller one it is made of: only the first is opened without making one
        direct = Choice(box=HIGH, count=2, item=RUNE, amount=2, owners=['末音'])
        material = Choice(box=ECHO, count=1, item=SMALL, amount=1, owners=['末音'])
        instead = Choice(box=ESSENCE, count=1, item=BOAR, amount=1, owners=['末音'])
        fewer = Choice(box=HIGH, count=1, item=RUNE, amount=1, owners=['末音'])
        assert picks_without_crafts([direct, material], [direct, instead]) == [direct]
        assert picks_without_crafts([direct], [fewer]) == picks_without_crafts([fewer], [direct]) == [fewer]

    def test_no_look_without_a_box(self, main):
        main.select_plan(self.plan(), {HIGH: 1})
        assert main.looked == []


class TestRun:
    """The line of the dashboard after a run"""

    def run(self, monkeypatch, plan, select='plan', boxes=((HIGH, 1),), line='', craft=True):
        main, saved = BagBox(Config('template'), device=SimDevice()), []
        main.config.SelectBoxHeld.Eta = line
        main.config.BagBox.Select = select
        main.config.BagBox.NextTeam = False
        main.config.BagBox.RuneCraft = craft
        monkeypatch.setattr(main, 'box_scan', lambda: dict(boxes))
        monkeypatch.setattr(main, 'box_open', lambda choice: 0)
        monkeypatch.setattr(main, 'ui_goto_main', lambda: None)
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: None)
        monkeypatch.setattr(B, 'plan_load', lambda config: plan)
        monkeypatch.setattr(B, 'plan_save', lambda config, plan: saved.append(plan))
        main.absent['米蒂'] = DAYS[:1]
        BagBox.run.__wrapped__(main) if hasattr(BagBox.run, '__wrapped__') else main.run()
        return main.config.SelectBoxHeld, saved

    def test_line(self, monkeypatch):
        now = int(time.time())
        plan = Plan(time=now, player_level=60, characters=[member('末音')], targets=[Targets()],
                    unread={'末音': '武器'})
        held, saved = self.run(monkeypatch, plan)
        assert held.Eta == '末音 武器' and saved[0].absent == {'米蒂': DAYS[:1]}
        # The next day all of it is read
        plan.unread = {}
        held, _ = self.run(monkeypatch, plan)
        assert (held.Eta, held.Progress) == ('-', 100)

    def test_no_plan(self, monkeypatch):
        held, saved = self.run(monkeypatch, None)
        assert (held.Eta, held.Progress) == ('今天的规划', 0) and not saved

    @pytest.mark.parametrize('craft, boxes, made', [
        (True, (), [(BOAR, 1)]), (True, ((HIGH, 1),), [(BOAR, 1)]), (False, (), []), (False, ((HIGH, 1),), [])])
    def test_runes_without_a_box(self, monkeypatch, craft, boxes, made):
        # The Planner counts a rune that can be made as covered: it is made with no select box in the bag as well
        plan = Plan(time=int(time.time()), player_level=60, characters=[member('末音')], targets=[Targets()],
                    needs=[Need(item=BOAR, amount=2, owner='末音', part='star')], stock={BOAR: 1, SMALL: 6})
        calls = []
        monkeypatch.setattr(BagBox, 'rune_craft', lambda self, item, count: calls.append((item, count)) or count)
        self.run(monkeypatch, plan, boxes=boxes, craft=craft)
        assert calls == made
        assert (plan.stock[BOAR], plan.stock[SMALL]) == ((2, 0) if made else (1, 6))

    def test_no_line_without_a_box(self, monkeypatch):
        # Nothing is made from a plan that was not read, and no box is kept closed by that
        plan = Plan(time=int(time.time()), player_level=60, characters=[member('末音')], targets=[Targets()],
                    needs=[Need(item=BOAR, amount=2, owner='末音', part='star')], stock={BOAR: 1, SMALL: 6},
                    unread={'末音': '武器'})
        monkeypatch.setattr(BagBox, 'rune_craft', lambda self, item, count: pytest.fail('made'))
        held, _ = self.run(monkeypatch, plan, boxes=())
        assert (held.Eta, held.Progress, held.Value, held.Total) == ('-', 100, 1, 1)

    def test_nothing_to_say(self, monkeypatch):
        assert self.run(monkeypatch, None, boxes=())[0].Eta == '-'
        # The player keeps them closed
        assert self.run(monkeypatch, None, select='never')[0].Eta == ''
        # The line of the last time goes
        assert self.run(monkeypatch, None, select='never', line='末音 武器')[0].Eta == '-'


def test_line_in_the_language_of_the_game(monkeypatch):
    monkeypatch.setattr(plan_module, 'game_lang', lambda: 'jp')
    # The words of the JP client, the CN one where they are the same
    assert held_text([('末音', '上装 武器')]) == 'モーレン トップス 武器'
    assert held_text([('末音', '头饰')]) == 'モーレン 頭飾り'
    assert held_text([('team row 1', ''), (HELD_BAG, '')]) == 'メンバー 1 +1'


def test_plan_file():
    plan = Plan(unread={'末音': '武器', 'team row 2': ''}, absent={'米蒂': DAYS[:2]})
    again = Plan.from_json(plan.to_json())
    assert again.unread == plan.unread and again.absent == plan.absent
    # 0.4.23 has a list of the names
    assert Plan.from_json({'unread': ['末音']}).unread == {'末音': ''} and Plan.from_json({'time': 1}).unread == {}
    # A file without the days: nothing was looked for yet, a bare number is no three looks
    for data in ({'time': 1}, {'time': 1, 'absent': {'米蒂': 3}}):
        assert Plan.from_json(data).absent == {} and Plan.from_json(data).time == 1


def test_items_have_keywords():
    assert Item.find(KIBO_ITEM[1]).cn.endswith('回响')
