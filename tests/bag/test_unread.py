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
from tasks.codex.record import CodexRecord
from tasks.item.keywords import Item
from tasks.kibo_planner import model as kibo_model
from tasks.kibo_planner.model import KiboBillRow, KiboGoal, KiboPlan
from tasks.planner.model import CharacterState, GearState, Need, Plan, StarState, Targets, allocate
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
        main.files = {}
        monkeypatch.setattr(B, 'ConfigFile', lambda config, name: SimpleNamespace(
            load=lambda: {'planned': [list(main.members)], **main.files}, save=main.files.update))
        monkeypatch.setattr(CodexRecord, 'for_config', lambda config: CodexRecord(SimpleNamespace(load=dict)))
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
        # 兰香子 lacks runes of the box, 莉莉 may as well
        main.members['兰香子'] = member('兰香子', star=StarState(rank=5, slotted=(False,) * 5))
        assert self.opened(main.select_plan(self.plan(), self.BOXES)[0])[HIGH] == {'末音', '兰香子'}
        main.members['莉莉'] = member('莉莉', star=None)
        opened = self.opened(main.select_plan(self.plan(), self.BOXES)[0])
        assert opened[HIGH] == {'末音'}
        assert opened[ESSENCE] == {'莉莉', '源千代', '兰香子'} and opened[ECHO] == {'kibo'}
        assert len(main.lines) == 1 and '莉莉' in main.lines[0]
        assert main.held == [('莉莉', '星赐')]

    def test_not_read_for_three_days(self, main, monkeypatch):
        # The 武器 of 源千代 is one the game data does not have, the 星赐 of 莉莉 does not come up. A box cannot be
        # closed again: what ranks after them waits for them, however long that takes. Runes wait for three days
        weapon = (GearState(slot=1, gear=0),)
        main.members.update(莉莉=member('莉莉', star=None), 源千代=member('源千代', gear=weapon),
                            兰香子=member('兰香子', star=StarState(rank=5, slotted=(False,) * 5)))
        # 末音 needs a 铁鬃统御·辉 more, it can be made of the smaller ones nobody needs
        plan = self.plan(stock={BOAR: 1, SMALL: 6})
        plan.needs.append(Need(item=BOAR, amount=2, owner='末音', part='star'))
        main.bag = {SMALL[1]: 6}
        held = [('莉莉', '星赐'), ('源千代', '武器')]
        for number, day in enumerate([*DAYS, '2026-12-26'], start=1):
            monkeypatch.setattr(B, 'server_day', lambda: day)
            for _ in range(2):
                # Again on the same day: still one look
                main.held.clear()
                main.lines.clear()
                choices, crafts = main.select_plan(plan, self.BOXES)
                assert self.opened(choices) == {HIGH: {'末音'}, ESSENCE: {'莉莉'}}
                assert crafts == ({BOAR: 1} if number >= 3 else {})
                # Said on every day, and on the dashboard
                assert main.held_boxes == ({'莉莉', '源千代'} if number >= 3 else set())
                assert main.held == held and all(any(who in line for line in main.lines) for who, _ in held)
        assert plan.missed == {'莉莉': DAYS, '源千代': DAYS}
        # The member after them is read all the same: its smaller runes are not used up, no box is opened for them
        wants = [want for want in main.next_team_wants(plan)[0] if want.owner.startswith('兰香子')]
        assert {want.owner.split()[1] for want in wants} == {'star', 'gear'} and not any(want.boxes for want in wants)
        # Read once: it counts again from the first day
        main.members['莉莉'] = member('莉莉')
        main.select_plan(plan, self.BOXES)
        assert plan.missed == {'源千代': DAYS}
        main.members['莉莉'] = member('莉莉', star=None)
        assert not main.select_plan(plan, self.BOXES)[1] and plan.missed['莉莉'] == ['2026-12-26']
        # Not in the next team any more
        del main.members['源千代']
        main.select_plan(plan, self.BOXES)
        assert set(plan.missed) == {'莉莉'}

    @pytest.mark.parametrize('unread', [dict(star=None), dict(gear=UNREAD), None])
    @pytest.mark.parametrize('day', [1, 3])
    def test_no_box_in_place_of_a_rune(self, main, monkeypatch, unread, day):
        # 末音 lacks one rune, the 6 smaller ones for it are there. 兰香子 after 莉莉, who was not read, needs one of
        # them: no box is opened for 末音 because of that, 莉莉 may need it
        boss = GiftBox.find('高级首领星赐秘礼')
        main.members['莉莉'] = member('莉莉', **unread) if unread is not None else None
        main.bag = {SMALL[1]: 6}
        monkeypatch.setattr(B, 'server_day', lambda: DAYS[2])
        bill = B.character_bill
        monkeypatch.setattr(B, 'character_bill', lambda state, targets, level: (
            {'star': [(SMALL, 1)]} if state.name == '兰香子' and needs else bill(state, targets, level)))
        plan = self.plan(stock={BOAR: 1, SMALL: 6})
        plan.needs[:] = [Need(item=BOAR, amount=2, owner='末音', part='star')]
        for needs in (True, False):
            plan.missed = {'莉莉': DAYS[:day - 1]}
            choices, crafts = main.select_plan(plan, {boss: 5})
            assert not choices and crafts == ({BOAR: 1} if day == 3 and not needs else {})

    def test_not_found_for_three_days(self, main, monkeypatch):
        # Not on the roster, but not every character of it was read: that is no look for `absent`
        main.members['莉莉'] = None
        plan = self.plan()
        for day in DAYS:
            monkeypatch.setattr(B, 'server_day', lambda: day)
            main.held.clear()
            assert self.opened(main.select_plan(plan, self.BOXES)[0]) == {HIGH: {'末音'}}
            assert main.held == [('莉莉', '')] and not main.absent
            wants, boxes, spare = main.next_team_wants(plan)
            assert not boxes and spare == (day == DAYS[-1]) and not any(want.boxes for want in wants)
            assert {want.owner.split()[0] for want in wants} == ({'源千代', '兰香子'} if spare else set())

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

    EGG_GOALS = [KiboGoal(goal_id=str(species), pillar=0, kind='combat_build', species_id=species, species_name=name,
                          owner='') for species, name in ((500054, '鹰嘴兽'), (500871, '玉鳞玄龙'))]

    @pytest.mark.parametrize('on, goals, opened, came_in, eggs, line, reads', [
        # None is the setting as it comes. Every egg of the box has another way: no goal, no box and no look
        (None, 0, {}, [], [], 'x2 stays closed', 0),
        (None, 1, {}, [], [50001010], 'x1 stays closed', 1), (True, 2, {}, [], [50001001, 50001010], None, 1),
        (False, 2, {}, [], [], None, 0),
        # A box was opened for it before: its egg may still lie in the bag or hatch
        (True, 1, {'50001010': '2026-12-25'}, [], [], 'x2 stays closed', 0),
        # The player got it since KiboCodex read last
        (True, 2, {}, [500054], [50001001], 'x1 stays closed', 1)])
    def test_select_eggs(self, main, monkeypatch, on, goals, opened, came_in, eggs, line, reads):
        def codex_read(self):
            seen.append(True)
            codex = CodexRecord(SimpleNamespace(load=dict))
            codex.update(came_in)
            codex.read = {500054, 500871}
            return codex
        lines, seen = [], []
        monkeypatch.setattr(B.KiboCodex, 'codex_read', codex_read)
        monkeypatch.setattr(B.logger, 'info', lines.append)
        kibo = kibo_model.kibo_plan_load(None)
        # The plan ranks others higher: that is for hatching and shops
        kibo.egg_priority = {50001002: 9.0, 50001009: 5.0}
        kibo.goals += self.EGG_GOALS[:goals]
        main.files['opened'] = opened
        if on is not None:
            main.config.BagBox.SelectEgg = on
        choices, _ = main.select_plan(self.plan(), {**self.BOXES, EGGS: 2})
        assert [c.item[1] for c in choices if c.box == EGGS] == eggs and len(seen) == reads
        assert [EGGS.cn in text and line in text for text in lines if 'closed' in text] == ([True] if line else [])
        # All else is opened as it was
        assert set(self.opened(choices)) - {EGGS} == set(self.BOXES)
        # The goals of an old plan are not trusted
        kibo.time -= 3 * 86400
        assert EGGS not in self.opened(main.select_plan(self.plan(), {EGGS: 2})[0])

    @pytest.mark.parametrize('reward', [True, False])
    def test_select_egg_is_written_down(self, main, monkeypatch, reward):
        # Also if the reward was not seen: the egg may be there, no second box for it
        choice = Choice(box=EGGS, count=1, item=('pet_egg', 50001001), amount=1)
        seen = [reward]
        for name, value in dict(option_find=object(), ui_ensure_index=None, handle_reward=None, ui_page_appear=True,
                                appear_then_click=False, box_select_close=None).items():
            monkeypatch.setattr(main, name, lambda *args, value=value, **kwargs: value)
        monkeypatch.setattr(main, 'handle_reward', lambda: bool(seen) and seen.pop())
        monkeypatch.setattr(main, 'loop', lambda timeout=0: range(3))
        monkeypatch.setattr(B, 'option_card', lambda button: None)
        monkeypatch.setattr(B, 'is_option_picked', lambda image, card: True)
        monkeypatch.setattr(main, 'box_picked', lambda choice, card: (1, 2))
        monkeypatch.setattr(B.OCR_BOX_TITLE, 'ocr_single_line', lambda image: EGGS.cn)
        assert main.box_select(choice) == int(reward)
        assert list(main.files['opened']) == ['50001001']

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
            return [Want(SMALL, n, '莉莉 star (next team)') for n in wants], not unread or bool(unread[1]), not unread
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
            return [], True, False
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

    def run(self, monkeypatch, plan, select='plan', boxes=((HIGH, 1),), line='', craft=True, team=None, opens=0):
        main, saved = BagBox(Config('template'), device=SimDevice()), []
        self.main, self.lines = main, []
        main.config.SelectBoxHeld.Eta = line
        main.config.BagBox.Select = select
        main.config.BagBox.NextTeam = team is not None
        main.config.BagBox.RuneCraft = craft
        monkeypatch.setattr(main, 'next_team_wants', lambda plan: team(main))
        monkeypatch.setattr(main, 'stock_look', lambda stock, team, more: True)
        monkeypatch.setattr(B.logger, 'info', self.lines.append)
        monkeypatch.setattr(main, 'box_scan', lambda: dict(boxes))
        monkeypatch.setattr(main, 'box_open', lambda choice: opens)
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
        # A rune is made with no select box in the bag as well
        plan, calls = self.boar(), []
        monkeypatch.setattr(BagBox, 'rune_craft', lambda self, item, count: calls.append((item, count)) or count)
        self.run(monkeypatch, plan, boxes=boxes, craft=craft)
        assert calls == made
        assert (plan.stock[BOAR], plan.stock[SMALL]) == ((2, 0) if made else (1, 6))
        assert plan.shortfall() == ({} if made else {BOAR: 1})
        # The dashboard of the Planner follows
        assert self.main.config.cross_get('Planner', 'PlanOverall', 'Progress') == (100 if made else 0)

    @staticmethod
    def boar(**kwargs):
        """末音 needs two 铁鬃统御·辉: one is there, one can be made of the 6 smaller ones"""
        stock = kwargs.pop('stock', {BOAR: 1, SMALL: 6})
        needs = allocate([Need(item=BOAR, amount=2, owner='末音', part='star')], stock)
        return Plan(time=int(time.time()), player_level=60, characters=[member('末音')], targets=[Targets()],
                    needs=needs, stock=stock, **kwargs)

    @staticmethod
    def needs_it(main):
        return [Want(SMALL, 1, '莉莉 star (next team)')], True, True

    @staticmethod
    def not_read(main):
        main.held.append(('莉莉', '星赐'))
        return [], True, False

    @staticmethod
    def not_read_needs_it(main):
        # Three days: only boxes wait for 莉莉
        main.held.append(('莉莉', '星赐'))
        main.held_boxes.add('莉莉')
        return [Want(SMALL, 1, '源千代 star (next team)', boxes=False)], True, True

    @pytest.mark.parametrize('kwargs, plan, why, line', [
        (dict(select='never'), {}, 'see its setting Select', ''),
        (dict(craft=False), {}, 'see its setting RuneCraft', '-'),
        # It is reached from the rune in the bag
        ({}, dict(stock={SMALL: 12}), 'Only a rune the bag shows can be made', '-'),
        (dict(team=needs_it), {}, 'by this team or the next one', '-'),
        # The line of the dashboard says it, no box or not
        (dict(team=not_read), {}, 'not read: 莉莉 星赐', '莉莉 星赐'),
        (dict(team=not_read_needs_it), {}, 'by this team or the next one', '莉莉 星赐'),
        ({}, dict(unread={'末音': '武器'}), 'not read: 末音 武器', '末音 武器'),
        # The rune shows, the page of 星赐合成 does not open
        ({}, {}, 'It did not work, see above', '-')])
    def test_rune_held_back_is_short(self, monkeypatch, kwargs, plan, why, line):
        plan = self.boar(**plan)
        short = plan.shortfall()
        monkeypatch.setattr(BagBox, 'rune_craft', lambda self, item, count: 0)
        held, _ = self.run(monkeypatch, plan, boxes=(), **kwargs)
        assert plan.shortfall() == short and short[BOAR] and held.Eta == line
        said, = [text for text in self.lines if 'could come from the bag' in str(text)]
        assert said.startswith('铁鬃统御·辉: ') and said.endswith(why)

    def test_box_opened_or_not(self, monkeypatch):
        # Two short, two boxes, one of them opens
        boss = GiftBox.find('高级首领星赐秘礼')
        box = 'common_item', boss.id
        plan = self.boar(stock={box: 2})
        self.run(monkeypatch, plan, boxes=((boss, 2),), opens=1)
        assert plan.shortfall() == {BOAR: 1} and plan.stock[box] == 1 and plan.stock[BOAR] == 1
        assert self.main.config.cross_get('Planner', 'PlanOverall', 'Progress') in range(1, 100)
        said, = [text for text in self.lines if 'could come from the bag' in str(text)]
        assert said.endswith('It did not work, see above')

    def test_no_line_without_a_box(self, monkeypatch):
        # Nothing is made from a plan that was not read, and there is nothing in the bag that waits for it
        plan = self.boar(stock={BOAR: 1, SMALL: 5}, unread={'末音': '武器'})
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
    plan = Plan(unread={'末音': '武器', 'team row 2': ''}, absent={'米蒂': DAYS[:2]}, missed={'莉莉': DAYS[:1]})
    again = Plan.from_json(plan.to_json())
    assert again.unread == plan.unread and again.absent == plan.absent and again.missed == plan.missed
    # 0.4.23 has a list of the names
    assert Plan.from_json({'unread': ['末音']}).unread == {'末音': ''} and Plan.from_json({'time': 1}).unread == {}
    # A file without the days: nothing was looked for yet, a bare number is no three looks
    for data in ({'time': 1}, {'time': 1, 'absent': {'米蒂': 3}}):
        assert Plan.from_json(data).absent == Plan.from_json(data).missed == {} and Plan.from_json(data).time == 1


def test_items_have_keywords():
    assert Item.find(KIBO_ITEM[1]).cn.endswith('回响')
