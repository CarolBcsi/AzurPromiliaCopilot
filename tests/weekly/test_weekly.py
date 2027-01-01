import os

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotDevice

from module.config.config import Config
from module.exception import ChestKeptError, GameStuckError
from tasks.combat.difficulty import DIFFICULTY_NAMES
from tasks.combat.tiers import TierMemory
from tasks.planner.model import EXP, Need, Plan
from tasks.weekly import weekly
from tasks.weekly.boss import boss_material, boss_pick
from tasks.weekly.keywords import WeeklyBoss
from tasks.weekly.weekly import WEEKLY_DIFFICULTY, Weekly
from tests.sim import GuardDevice, SimDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestWeekly:
    @image('weekly/catalog.webp')
    def test_catalog(self, main: Weekly):
        assert main.weekly_remain_get() == 3
        assert main.weekly_get_cost(WeeklyBoss.find("WeeklyBoss_1"), 1) == 40
        assert main.stamina_read_top() == 35

    @image('weekly/chest.webp')
    def test_chest(self, main: Weekly):
        assert main.weekly_remain_get(chest=True) == 3
        assert main.stamina_read_chest() == 36

    @image('weekly/catalog_low.webp')
    def test_catalog_low(self, main: Weekly):
        assert main.weekly_remain_get() == 1
        assert main.stamina_read_top() == 9
        assert main.weekly_boss_set(WeeklyBoss.find('WeeklyBoss_1'))


class TestWeeklyJP:
    @image('weekly/jp_boss_page.webp')
    def test_selected_boss_in_japanese(self, main: Weekly):
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            # 暗焰兽 is シャドウブレイズ, already the boss of the page
            assert main.weekly_boss_set(WeeklyBoss.find('暗焰兽'))
        finally:
            set_game_lang('cn')


class SlidingBar(SimDevice):
    """往厄残影 while it opens: for its first looks the bar has no locks and the ring sits on I"""
    slide = 3

    def __init__(self, clock, file, slide=3):
        self.still = image_load(os.path.join(ROOT, 'collection', file))
        self.opening = self.still.copy()
        # the locks of III..VI, painted with the bar between them
        for x in (1002, 1058, 1113, 1169):
            self.opening[255:282, x - 10:x + 10] = self.still[255:282, 1026:1027]
        self.looks = 0
        self.slide = slide
        super().__init__(clock)

    def render(self):
        self.looks += 1
        return self.opening if self.looks <= self.slide else self.still


class TestTier:
    def test_opening_bar(self, clock):
        """Live 12-07 .. 12-21: 4 of 10 pages read VI unlocked, 0.2 s after the page was there"""
        main = Weekly(Config('template'), device=SlidingBar(clock, 'weekly/catalog.webp'))
        assert main.difficulty_unlocked(WEEKLY_DIFFICULTY) == 6
        assert main.difficulty_wait(lambda: WEEKLY_DIFFICULTY)[1] == 2

    def test_bar_never_stands(self, clock):
        # the last thing known is the selected one: never a tier that may be locked
        device = SlidingBar(clock, 'weekly/catalog.webp')
        frames = [device.opening, device.still]
        device.render = lambda: frames.append(frames.pop(0)) or frames[-1]
        main = Weekly(Config('template'), device=device)
        assert main.difficulty_wait(lambda: WEEKLY_DIFFICULTY)[1] == 1


def need(item, short):
    return Need(item=item, amount=max(short, 1), owner='a', part='star', short=short)


class TestBoss:
    def test_pick(self):
        first, second, third = sorted(WeeklyBoss.all(), key=lambda b: b.sort)[:3]
        bosses = [first, second, third]
        assert boss_pick(None, []) is None
        assert boss_pick(None, bosses) == first
        # What the first character of the plan lacks
        needs = [need(EXP, 100), need(boss_material(first), 0), need(boss_material(third), 1),
                 need(boss_material(second), 5)]
        plan = Plan(player_level=60, needs=needs)
        assert boss_pick(plan, bosses) == third
        # Its boss has no card yet
        assert boss_pick(plan, [first, second]) == second
        # Nothing is short: the least in the bag
        plan = Plan(player_level=60, stock={boss_material(first): 27, boss_material(second): 3,
                                            boss_material(third): 5})
        assert boss_pick(plan, bosses) == second


class CardRow(SimDevice):
    """
    The row of boss cards: 262 px from one to the next, two fit on the page. Only the name bars are drawn, so no card
    has a picture that is known, the names come from RowOcr
    """
    pitch = 262
    selected = 0
    # Between the bars, as dark as they are on CN 12-30: (200, 200, 200) is light
    behind = (200, 200, 200)

    def __init__(self, clock, names, offset=0):
        self.names = names
        self.offset = offset
        # What a drag moves the row by, 0 is a lost one
        self.moves = []
        super().__init__(clock)

    @property
    def end(self):
        return max(len(self.names) * self.pitch - 550, 0)

    def left(self, index):
        return 79 + index * self.pitch - self.offset

    def render(self):
        image = np.full((720, 1280, 3), 200, dtype=np.uint8)
        image[620:660, 33:615] = self.behind
        for index in range(len(self.names)):
            x = self.left(index)
            image[632:652, min(max(x, 33), 600):min(max(x + 214, 33), 600)] = (49, 49, 52)
        return image

    def on_drag(self, p1, p2):
        assert self.slow
        move = self.moves.pop(0) if self.moves else 290
        self.offset = min(max(self.offset + (move if p2[0] < p1[0] else -move), 0), self.end)

    def index(self, area):
        return int((area[0] + area[2]) / 2 - 79 + self.offset) // self.pitch

    def on_click(self, button):
        self.selected = self.index(button.area)


class TestCards:
    @pytest.fixture
    def bosses(self):
        return sorted(WeeklyBoss.all(), key=lambda boss: boss.sort)

    @pytest.fixture
    def make(self, clock, monkeypatch, bosses):
        def build(names=None, offset=0):
            device = CardRow(clock, [boss.cn for boss in bosses] if names is None else names, offset)
            main = Weekly(Config('template'), device=device)

            class RowOcr:
                def __init__(self, area, name=''):
                    self.area = area

                def ocr_single_line(self, image):
                    return device.names[device.selected if self.area[1] < 500 else device.index(self.area)]
            monkeypatch.setattr('tasks.weekly.weekly.Ocr', RowOcr)
            return main
        return build

    @pytest.mark.parametrize('offset', [0, 100, 236])
    def test_all_read(self, make, bosses, offset):
        # On JP the page may open with the row at its right end: only the bosses from there on were found
        assert set(make(offset=offset).weekly_bosses()) == set(bosses)

    @pytest.mark.parametrize('index', [0, 1, 2])
    @pytest.mark.parametrize('offset', [0, 236])
    def test_select(self, make, bosses, index, offset):
        main = make(offset=offset)
        main.device.selected = 1 if index != 1 else 0
        assert main.weekly_boss_set(bosses[index])
        assert main.device.selected == index

    def test_dark_behind_the_row(self, make, bosses, monkeypatch):
        # CN 12-30: 暗焰兽 stood behind the row, two cards were one bar and the left one was missed. The first boss was
        # "not unlocked" and auto took another one
        plan = Plan(player_level=60, needs=[need(boss_material(bosses[0]), 1)])
        monkeypatch.setattr('tasks.weekly.weekly.plan_load', lambda config: plan)
        main = make()
        main.device.behind = (74, 66, 62)
        assert set(main.weekly_bosses()) == set(bosses)
        assert main.weekly_boss_choose() == bosses[0]

    def test_card_that_is_missed(self, make, bosses, monkeypatch):
        # Only the right one of two cards is found: there is one before it, and it may be the wanted one
        plan = Plan(player_level=60, needs=[need(boss_material(bosses[0]), 1)])
        monkeypatch.setattr('tasks.weekly.weekly.plan_load', lambda config: plan)
        ends = weekly.card_ends
        monkeypatch.setattr(weekly, 'card_ends', lambda image: ends(image)[-1:])
        assert make().weekly_boss_choose() == bosses[0]
        assert make(['', bosses[1].cn, bosses[2].cn]).weekly_boss_choose() is None

    def test_short_and_lost_drags(self, make, bosses):
        # Opened in the middle, one drag to the left and one to the right are lost, the others are short
        main = make(offset=150)
        main.device.selected = 1
        main.device.moves = [60, 0, 60, 60, 0, 0, 90, 0, 90, 90]
        assert main.weekly_boss_set(bosses[2])
        assert main.device.selected == 2
        assert not main.device.moves

    def test_stops_at_the_boss(self, make, bosses):
        main = make(offset=236)
        main.device.selected = 1
        assert main.weekly_boss_set(bosses[0])
        assert len(main.device.drags) == 1

    def test_boss_without_a_card(self, make, bosses):
        main = make([boss.cn for boss in bosses[:2]])
        assert not main.weekly_boss_set(bosses[2])
        assert not main.device.clicks
        # two to the left end, two to the right end
        assert len(main.device.drags) == 4
        assert set(main.weekly_row) == set(bosses[:2])

    @pytest.mark.parametrize('name', ['', 'の舞', '翼'])
    def test_unread_stays_unread(self, make, bosses, name):
        main = make([bosses[0].cn, name, bosses[2].cn])
        assert not main.weekly_boss_set(bosses[1])
        assert not main.device.clicks
        assert set(main.weekly_row) == {bosses[0], None, bosses[2]}

    def test_title_decides(self, make, bosses):
        # The card was taken for the boss, the page shows another one
        main = make()
        main.device.selected = 1
        main.device.on_click = lambda button: None
        assert not main.weekly_boss_set(bosses[0])

    def test_auto_does_not_take_another_boss(self, make, bosses, monkeypatch):
        plan = Plan(player_level=60, needs=[need(boss_material(bosses[1]), 1)])
        monkeypatch.setattr('tasks.weekly.weekly.plan_load', lambda config: plan)
        assert make().weekly_boss_choose() == bosses[1]
        # Its card is not told: it may be there
        assert make([bosses[0].cn, '', bosses[2].cn]).weekly_boss_choose() is None
        # A card that is not told, the wanted one is another
        assert make([bosses[0].cn, bosses[1].cn, '']).weekly_boss_choose() == bosses[1]
        # Every card is told and it has none: not unlocked
        assert make([bosses[0].cn]).weekly_boss_choose() == bosses[0]
        # Nothing read was the first boss
        assert make([]).weekly_boss_choose() is None
        assert make(['', '']).weekly_boss_choose() is None

    def test_looks_are_not_one_drag_for_ever(self, make, bosses, clock):
        main = make([bosses[0].cn, '', '', '', ''])
        row, main.device = main.device, GuardDevice(clock)
        main.device.render, main.device.on_drag = row.render, lambda p1, p2: row.on_drag(p1, p2)
        row.slow = True
        # Every drag moves a little: each way takes all of its drags
        row.moves = [20] * 100
        for _ in range(3):
            assert bosses[2] not in main.weekly_bosses()
            assert not main.weekly_boss_set(bosses[2])
        assert len(main.device.drags) > 36


def frame(name):
    return image_load(os.path.join(ROOT, 'collection', 'weekly', name))


class JpRow(SimDevice):
    """The two ends of the row on JP"""

    def __init__(self, clock, right=True, spoil=()):
        self.views = [frame('jp_boss_page.webp'), frame('jp_boss_row_end.webp')]
        for area in spoil:
            x1, y1, x2, y2 = area
            for view in self.views:
                view[y1:y2, x1:x2] = view[y1:y2, x1:x2][:, ::-1]
        self.right = right
        super().__init__(clock)

    def render(self):
        return self.views[self.right]

    def on_drag(self, p1, p2):
        self.right = p2[0] < p1[0]


class TestCardsOnFrames:
    # The art of the cards, all of it above the name bars
    ART = (25, 575, 615, 631)

    def bosses(self, device):
        main = Weekly(Config('template'), device=device)
        return [card.boss.cn if card.boss else None for card in main.weekly_cards()]

    @pytest.fixture
    def no_names(self, monkeypatch):
        monkeypatch.setattr('tasks.weekly.weekly.Ocr.ocr_single_line', lambda self, image: '')

    def test_by_picture(self, clock, no_names):
        assert self.bosses(JpRow(clock, right=False)) == ['暗焰兽', '双翼之舞']
        assert self.bosses(JpRow(clock, right=True)) == ['双翼之舞', '灾陨者']

    @pytest.mark.parametrize('name', ['catalog.webp', 'catalog_low.webp'])
    def test_by_picture_cn(self, no_names, name):
        assert self.bosses(ScreenshotDevice(frame(name))) == ['暗焰兽']

    def test_by_name(self, clock):
        """Another picture on the cards: the name on the bar tells the boss, never another one"""
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert self.bosses(JpRow(clock, right=False, spoil=[self.ART])) == ['暗焰兽', '双翼之舞']
            assert self.bosses(JpRow(clock, right=True, spoil=[self.ART])) == ['双翼之舞', '灾陨者']
        finally:
            set_game_lang('cn')

    @pytest.mark.parametrize('name', ['catalog.webp', 'catalog_low.webp'])
    def test_by_name_cn(self, name):
        image = frame(name)
        x1, y1, x2, y2 = self.ART
        image[y1:y2, x1:x2] = image[y1:y2, x1:x2][:, ::-1]
        assert self.bosses(ScreenshotDevice(image)) == ['暗焰兽']

    @pytest.mark.parametrize('name, bosses', [
        ('cn_boss_row_dark.webp', ['暗焰兽', '双翼之舞']), ('cn_boss_row_dark_end.webp', ['双翼之舞', '灾陨者'])])
    @pytest.mark.parametrize('known', [True, False])
    def test_dark_row_cn(self, name, bosses, known):
        # CN 12-30: the left card of both was missed, by picture and by name
        image = frame(name)
        if not known:
            x1, y1, x2, y2 = self.ART
            image[y1:y2, x1:x2] = image[y1:y2, x1:x2][:, ::-1]
        assert self.bosses(ScreenshotDevice(image)) == bosses

    def test_neither(self, clock, no_names):
        # The card is there, the boss on it stays unknown
        assert self.bosses(JpRow(clock, spoil=[self.ART])) == [None, None]

    @pytest.mark.parametrize('name', ['chest.webp', 'settlement.webp'])
    def test_no_cards(self, name):
        assert self.bosses(ScreenshotDevice(frame(name))) == []

    def test_opened_at_the_right_end(self, clock):
        # The three bosses were ルダリス alone, or none
        main = Weekly(Config('template'), device=JpRow(clock))
        assert {boss.cn for boss in main.weekly_bosses()} == {'暗焰兽', '双翼之舞', '灾陨者'}


class StubWeekly(Weekly):
    """A boss with every difficulty up to `unlocked` open; a fight at `lose` or above is lost"""

    def __init__(self, unlocked=2, lose=9, remain=3, level=60):
        super().__init__(Config('template', task='Weekly'), device=ScreenshotDevice(
            np.zeros((720, 1280, 3), dtype=np.uint8)))
        self.unlocked, self.lose, self.remain = unlocked, lose, remain
        self.unread = False
        self.runs = []
        self.delays = []
        self.config.task_delay = lambda **kwargs: self.delays.append(kwargs)
        self.calls = []
        self.config.task_call = lambda task, force_call=True: self.calls.append((task, force_call))
        self.grow = {'TeamStar': True, 'TeamRankUp': True, 'RankUpBoss': True}
        self.config.cross_get = lambda task, group, arg, default=None: self.grow.get(arg, default)
        self.plan = Plan(player_level=level)

    def combat_leftover(self, skip_first_screenshot=True):
        return False

    def ui_ensure(self, destination, skip_first_screenshot=True):
        pass

    def combat_call_quests(self):
        pass

    def weekly_remain_get(self, chest=False, skip_first_screenshot=True):
        return self.remain

    def weekly_bosses(self):
        return [WeeklyBoss.find('WeeklyBoss_1')]

    def weekly_boss_set(self, boss, skip_first_screenshot=True):
        return True

    def weekly_get_cost(self, boss, difficulty):
        return 40

    def stamina_get(self, chest=False, skip_first_screenshot=True):
        return 0

    def difficulty_set(self, bar, difficulty, *args, **kwargs):
        wanted = self.unlocked if difficulty == 'highest' else DIFFICULTY_NAMES.index(difficulty) + 1
        self.fighting = min(wanted, self.unlocked)
        return DIFFICULTY_NAMES[self.fighting - 1]

    def combat(self, cost, limit=0, reserve=0, claim=True):
        won = self.fighting < self.lose
        self.combat_result = 'won' if won else 'lost'
        self.combat_defeated = not won
        self.runs.append((self.fighting, claim and won))
        if won:
            self.unlocked = min(max(self.unlocked, self.fighting + 1), 6)
        done = limit if won else 0
        if claim and won and self.unread:
            self._combat_chest_leave('neither its price nor its multiplier is read', unread=True)
            if self.unread == 'first clear':
                raise ChestKeptError
        self.combat_claimed = done if claim and not self.unread else 0
        self.remain -= self.combat_claimed
        return done


@pytest.fixture
def stub(monkeypatch):
    def make(**kwargs):
        main = StubWeekly(**kwargs)
        monkeypatch.setattr('tasks.weekly.weekly.plan_load', lambda config: main.plan)
        return main
    return make


class TestRun:
    def test_defaults(self, stub):
        main = stub()
        assert (main.config.Weekly.Boss, main.config.Weekly.Difficulty) == ('auto', 'highest')

    def test_climb_then_claim_below_the_loss(self, stub):
        main = stub(unlocked=2, lose=4)
        main.run()
        # II and III won without the chest, IV lost: the claims of the week are made at III
        assert main.runs == [(2, False), (3, False), (4, False), (3, True)]
        assert main.remain == 0
        assert main.delays == [{'server_update': 'weekday1-04:00'}]

    def test_chest_unread(self, stub, monkeypatch, tmp_path):
        # 01-01: two won fights without their chests, the second after the stamina was there again
        from tasks.combat.tiers import TierMemory
        monkeypatch.setattr('tasks.weekly.weekly.TierMemory', lambda config: TierMemory(config, folder=str(tmp_path)))
        main = stub(unlocked=2, lose=3)
        main.unread = True
        sent = []
        monkeypatch.setattr('module.notify.send', lambda *args: sent.append(args))
        main.run()
        fights = len(main.runs)
        assert main.runs[-1] == (2, True) and main.delays == [{'server_update': '04:00'}]
        main.run()
        assert len(main.runs) == fights and main.delays == [{'server_update': '04:00'}] * 2
        assert len(sent) == 1

    def test_chest_unread_of_a_first_clear(self, stub, monkeypatch, tmp_path):
        # The game asks about the chest: ChestKeptError, a restart, and the same fight and message again
        from tasks.combat.tiers import TierMemory
        monkeypatch.setattr('tasks.weekly.weekly.TierMemory', lambda config: TierMemory(config, folder=str(tmp_path)))
        sent = []
        monkeypatch.setattr('module.notify.send', lambda *args: sent.append(args))
        main = stub(unlocked=2, lose=3)
        main.unread = 'first clear'
        with pytest.raises(ChestKeptError):
            main.run()
        main = stub(unlocked=2, lose=3)
        main.run()
        assert main.runs == [] and main.delays == [{'server_update': '04:00'}]
        assert len(sent) == 1

    @pytest.mark.parametrize('error, tries', [(ChestKeptError, 1), (GameStuckError, 2)])
    def test_stuck_climb_is_not_repeated(self, stub, monkeypatch, tmp_path, error, tries):
        # Each run after the restart fought the whole climb again: twice at once, then after 30 min and 2 h
        week = ['2026-12-28']
        monkeypatch.setattr('tasks.combat.tiers.server_week', lambda: week[0])
        monkeypatch.setattr('tasks.weekly.weekly.TierMemory', lambda config: TierMemory(config, folder=str(tmp_path)))

        def run():
            main = stub(unlocked=2)
            fight = main.combat

            def combat(cost, limit=0, reserve=0, claim=True):
                done = fight(cost, limit, reserve, claim)
                if not claim:
                    main.unlocked = 2
                    raise error('Wait too long')
                return done
            main.combat = combat
            return main
        for week[0] in ('2026-12-28', '2027-01-04'):
            for _ in range(tries):
                main = run()
                with pytest.raises(error):
                    main.run()
                assert main.runs == [(2, False)]
            main = run()
            main.run()
            assert main.runs == [(2, True)]
            assert main.remain == 0

    def test_climb_to_the_top(self, stub):
        main = stub(unlocked=5, level=70)
        main.run()
        assert main.runs == [(5, False), (6, True)]

    def test_no_climb_above_the_player_level(self, stub):
        main = stub(unlocked=1, level=1)
        main.run()
        assert main.runs == [(1, True)]

    def test_chosen(self, stub):
        main = stub(unlocked=5, lose=4)
        main.config.Weekly.Difficulty = 'IV'
        main.run()
        assert main.runs == [(4, False), (3, True)]

    def test_every_one_lost(self, stub):
        main = stub(unlocked=2, lose=1)
        main.run()
        # I was cleared to open II: it gets a second try
        assert main.runs == [(2, False), (1, False), (1, False)]
        assert main.remain == 3
        assert main.delays == [{'server_update': '04:00'}]

    def test_boss_not_found(self, stub):
        first, second, third = sorted(WeeklyBoss.all(), key=lambda b: b.sort)[:3]
        hour, day = {'minute': 60, 'server_update': '04:00'}, {'server_update': '04:00'}
        for row, delay in (
                # Every card is told, this boss has none
                ([second, third], day),
                # Nothing read at all, a card that is not told, a card that does not open its boss: no lock
                ([], hour), ([second, None], hour), ([first, second], hour)):
            main = stub()
            main.weekly_boss_set = lambda boss: False
            main.weekly_row = row
            main.run()
            assert main.delays == [delay]
            assert not main.runs

    def test_auto_without_a_sure_boss(self, stub):
        main = stub()
        main.weekly_bosses = lambda: []
        main.run()
        assert main.delays == [{'minute': 60, 'server_update': '04:00'}]
        assert not main.runs

    def test_growth_called(self, stub):
        """The material a character waits for is claimed: Planner and Grow ran before, they run again the same day"""
        item = boss_material(WeeklyBoss.find('WeeklyBoss_1'))
        short = Need(item, 1, '源千代', 'star', short=1)
        for grow, needs, lose, calls in (
                (True, [short], 9, [('Planner', False), ('Grow', False)]),
                # Nothing claimed, nobody waits for it, owned already, the player makes the 临阶
                (True, [short], 1, []),
                (True, [], 9, []),
                (True, [Need(item, 1, '源千代', 'star')], 9, []),
                (False, [short], 9, [])):
            main = stub(unlocked=6, lose=lose)
            main.plan.needs = needs
            main.grow['RankUpBoss'] = grow
            main.run()
            assert main.calls == calls
        main = stub()
        main.plan = None
        main.weekly_call_growth(WeeklyBoss.find('WeeklyBoss_1'))
        assert main.calls == []
