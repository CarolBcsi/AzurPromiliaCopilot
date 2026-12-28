"""What a cut-off fight of 危机讨伐 has spent (tasks/crisis/key_record.py) and how the task goes on after it"""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image

from module.config.config_file import ConfigFile
from module.exception import GameStuckError
from module.report import undone
from tasks.combat.combat import Combat
from tasks.crisis import crisis, key_record
from tasks.crisis.crisis import Crisis
from tasks.crisis.key_record import KeyRecord
from tasks.crisis.keywords import CrisisStage
from tests.crisis.test_crisis import StubCrisis

CST = timezone(timedelta(hours=8))
STAGE = 'CrisisStage_10608'


def prepare(self, skip_first_screenshot=True):
    """The ready page of Combat, what Crisis does around it stays"""
    self.combat_resource = self.combat_resource_get()
    return self.combat_remaining(self.combat_resource) > 0


@pytest.fixture
def day(monkeypatch, tmp_path, price):
    """Monday 12-28, the configs in a folder of their own"""
    state = {'day': '2026-12-28', 'week': '2026-12-28', 'folder': str(tmp_path)}
    monkeypatch.setattr(key_record, 'server_day', lambda now=None: state['day'] if now is None else str(
        (now - timedelta(hours=4)).date()))
    monkeypatch.setattr(crisis, 'server_day', lambda: state['day'], raising=False)
    monkeypatch.setattr(crisis, 'server_week', lambda: state['week'])
    monkeypatch.setattr(crisis, 'KeyRecord', lambda config: KeyRecord(config, folder=state['folder']))
    monkeypatch.setattr(Combat, 'combat_prepare', prepare)
    monkeypatch.setattr(type(Main().config.CrisisRunsToday), 'update', lambda self: None)
    monkeypatch.setattr(type(Main().config.WeeklyActivity), 'update', lambda self: None)
    return state


class Main(StubCrisis):
    """
    The real combat() of the task on a game of numbers: `fights` says how each one ends, 'direct' at MVP without a
    chest, 'stuck' before and 'stuck_paid' after the key was taken, 'free' at MVP without taking one
    """

    def __init__(self, keys=11, fights=(), today=0, runs=1, stage=STAGE):
        super().__init__({6: {10608: True}}, keys=keys)
        self.config.Crisis.Stage, self.config.Crisis.KeyUse = stage, 'fixed'
        self.config.Crisis.DailyRuns = runs
        self.config.CrisisRunsToday.Value = today
        self.fights, self.fought = list(fights), 0
        self.shown, self.prices = [], []
        self.device.screenshot = lambda: None

    combat = Combat.combat

    def loop(self, skip_first=True, timeout=None):
        yield from range(8)

    def ui_page_appear(self, page):
        return True

    def ticket_read(self, currency, where='catalog'):
        return self.shown.pop(0) if self.shown else self.keys[currency]

    def ticket_get(self, where='catalog', currency=None, skip_first_screenshot=True):
        currency = currency or self.crisis_currency
        if currency == 411 and self.keys[411] is not None:
            self.config.CrisisKey.set(self.keys[411], error='cap')
        return self.keys[currency]

    def combat_execute(self, skip_first_screenshot=True):
        self.fought += 1
        how = self.fights.pop(0)
        if how in ('direct', 'stuck_paid'):
            self.keys[411] -= 1
        if how.startswith('stuck'):
            raise GameStuckError('Wait too long')
        if how == 'lost':
            return False
        self.combat_result = 'won'
        return True

    def combat_defeat_exit(self):
        pass

    def appear(self, button, interval=0, similarity=None):
        return False

    def _direct_result(self):
        return bool(self.fought)

    def is_combat_ready(self):
        return True


@pytest.fixture
def price(monkeypatch):
    """The price on the stage card, those of Main.prices first"""
    prices = []
    monkeypatch.setattr(crisis, 'Digit', lambda *args, **kwargs: SimpleNamespace(
        ocr_single_line=lambda image: prices.pop(0) if prices else 1))
    return prices


def again(main, **kwargs):
    """The task after a restart of the game or of APC: only what is saved is left"""
    out = Main(keys=main.keys[411], today=main.config.CrisisRunsToday.Value, **kwargs)
    out.config.WeeklyActivity.Value = main.config.WeeklyActivity.Value
    out.config.CrisisKey.Value, out.config.CrisisKey.Time = main.config.CrisisKey.Value, main.config.CrisisKey.Time
    return out


def record(day, main):
    return KeyRecord(main.config, folder=day['folder'])


@pytest.mark.parametrize('stage', [STAGE, 'auto'])
class TestCutOff:
    def test_nothing_spent(self, day, stage):
        """The owner's account 12-28 04:49: 11 keys, a lesson card stopped the fight, the second try won at 05:00"""
        first = Main(keys=11, fights=['stuck'], stage=stage)
        with pytest.raises(GameStuckError):
            first.run()
        assert first.config.CrisisRunsToday.Value == 0
        second = again(first, fights=['direct'], stage=stage)
        second.run()
        assert second.fought == 1 and second.keys[411] == 10
        assert second.config.CrisisRunsToday.Value == 1
        assert record(day, second).pending() is None

    def test_paid(self, day, stage):
        first = Main(keys=11, fights=['stuck_paid'], stage=stage)
        with pytest.raises(GameStuckError):
            first.run()
        second = again(first, stage=stage)
        second.run()
        assert second.fought == 0 and second.config.CrisisRunsToday.Value == 1

    @pytest.mark.parametrize('spent', [0, 1])
    def test_cut_off_at_the_claim(self, day, monkeypatch, stage, spent):
        """领取 was decided, and the game died before or after it: the keys tell, not the decision"""
        first = Main(keys=11, fights=['direct'], stage=stage)

        def die(self, skip_first_screenshot=True):
            self.combat_done, self.combat_claimed = 1, 1
            raise GameStuckError('Wait too long')
        monkeypatch.setattr(first, 'combat_finish', die.__get__(first))
        first.keys[411] += 1 - spent
        first.shown = [11] * 9
        with pytest.raises(GameStuckError):
            first.run()
        assert first.keys[411] == 11 - spent
        second = again(first, fights=['direct'], stage=stage)
        second.run()
        assert second.fought == 1 - spent and second.keys[411] == 10
        assert second.config.CrisisRunsToday.Value == 1

    def test_one_of_two_paid(self, day, stage):
        first = Main(keys=11, fights=['stuck_paid'], runs=2, stage=stage)
        with pytest.raises(GameStuckError):
            first.run()
        second = again(first, fights=['direct'], runs=2, stage=stage)
        second.run()
        assert second.fought == 1 and second.config.CrisisRunsToday.Value == 2

    def test_a_chest_between(self, day, stage):
        """DailyQuest runs before the second try, a chest of the week has a key"""
        first = Main(keys=11, fights=['stuck_paid'], stage=stage)
        first.config.WeeklyActivity.Value = 40
        with pytest.raises(GameStuckError):
            first.run()
        first.keys[411] += 1
        first.config.WeeklyActivity.Value = 60
        second = again(first, stage=stage)
        second.run()
        assert second.fought == 0 and second.config.CrisisRunsToday.Value == 1

    def test_does_not_add_up(self, day, stage):
        """More keys than before from nowhere: no regular stage, in the log, in the report, and not tomorrow"""
        first = Main(keys=8, fights=['stuck'], stage=stage)
        with pytest.raises(GameStuckError):
            first.run()
        first.keys[411] = 9
        second = again(first, stage=stage)
        second.run()
        assert second.fought == 0 and second.delays == [{'server_update': True}]
        row = {'day': day['day'], 'level': {}, 'quests': {}, 'tasks': {}}
        for lang, words in (('zh-CN', '危机讨伐：有一场战斗中断'), ('en-US', 'Crisis: a fight was cut off')):
            lines = [line for line in undone(second.config, row, lang, current=False, folder=day['folder'])
                     if line.startswith(words)]
            assert len(lines) == 1 and '8' in lines[0] and '9' in lines[0]
        day['day'] = '2026-12-29'
        third = again(second, fights=['direct'], stage=stage)
        third.run()
        assert third.fought == 1

    def test_keys_not_readable_after_it(self, day, stage):
        first = Main(keys=8, fights=['stuck'], stage=stage)
        with pytest.raises(GameStuckError):
            first.run()
        second = again(first, stage=stage)
        # Never the same twice: today again, nothing is decided
        second.shown = [8, 3, 8, 3, 8, 3, 8, 3]
        second.run()
        assert second.fought == 0 and second.delays == [{'minute': 60, 'server_update': True}]
        third = again(second, fights=['direct'], stage=stage)
        # One misread digit
        third.shown = [3, 8, 8]
        third.run()
        assert third.fought == 1 and third.config.CrisisRunsToday.Value == 1

    @pytest.mark.parametrize('content', ['', '{}', '[1]', '{"day": 5}', '{"version":1,"day":"2026-12-28"}',
                                         '{"version":7}', '{"version":1,"day":"2026-12-28","expected":1}',
                                         '{"version":1,"day":"2099-01-01"}'])
    @pytest.mark.parametrize('dashboard, today', [
        (8, 0), (9, 1), (None, 0),
        # Of yesterday, or from before a chest: nothing says a fight was open
        ('old', 0), (7, 0)])
    def test_file_not_readable(self, day, stage, content, dashboard, today):
        main = Main(keys=8, fights=['direct'], stage=stage)
        file = record(day, main).file.file
        with open(file, 'w', encoding='utf-8') as f:
            f.write(content)
        main.config.CrisisKey.Value = dashboard if isinstance(dashboard, int) else 9
        main.config.CrisisKey.Time = datetime(2026, 12, 27 if dashboard in ('old', None) else 28, 12, tzinfo=CST)
        main.run()
        # The key that is missing since the last look counts, else the day goes on
        assert main.fought == 1 - today and main.config.CrisisRunsToday.Value == 1
        with open(file, encoding='utf-8') as f:
            assert json.load(f)['closed'] is True


class TestDirect:
    def test_over_the_cap(self, day):
        # 11 of 10 on 12-28: the keys of the chests go over it
        main = Main(keys=11, fights=['direct', 'direct'], runs=2)
        main.config.Crisis.Stage = 'auto'
        main.run()
        assert main.config.CrisisRunsToday.Value == 2 and main.keys[411] == 9

    def test_the_counter_is_late(self, day):
        # The old balance for some looks after the way back: not read as nothing paid
        main = Main(keys=11, fights=['direct', 'direct'], runs=2, stage='auto')
        execute = main.combat_execute

        def late():
            main.shown = [main.keys[411]] * 4
            return execute()
        main.combat_execute = late
        main.run()
        assert main.fought == 2 and main.config.CrisisRunsToday.Value == 2

    @pytest.mark.parametrize('use, runs, keys, today, fought', [
        ('fixed', 3, 8, 0, 3), ('fixed', 3, 8, 1, 2),
        # Fewer keys than runs, and 0 for all of them
        ('fixed', 5, 2, 0, 2), ('fixed', 0, 4, 0, 4),
        # Monday: one is kept for each day after it
        ('auto', 1, 8, 0, 2)])
    def test_all_runs_of_a_chosen_stage(self, day, monkeypatch, use, runs, keys, today, fought):
        # Without a chest there is no 再次挑战: the next run starts at the page again
        monkeypatch.setattr(crisis, 'server_date', lambda: datetime(2026, 12, 28).date())
        main = Main(keys=keys, fights=['direct'] * 9, runs=runs, today=today)
        main.config.Crisis.KeyUse = use
        main.run()
        assert main.fought == fought and main.keys[411] == keys - fought
        assert main.config.CrisisRunsToday.Value == today + fought
        assert main.delays == [{'server_update': True}] and record(day, main).pending() is None

    @pytest.mark.parametrize('fights, fought, today', [
        # The keys do not tell, a defeat
        (['direct', 'free'], 2, 1), (['direct', 'lost'], 2, 1), (['free'], 1, 0), (['lost'], 1, 0)])
    def test_a_chosen_stage_stops(self, day, fights, fought, today):
        main = Main(keys=8, fights=fights + ['direct'] * 5, runs=5)
        main.run()
        assert main.fought == fought and main.config.CrisisRunsToday.Value == today

    def test_a_chosen_stage_when_apc_stops(self, day, monkeypatch):
        main = Main(keys=8, fights=['direct'] * 5, runs=5)
        monkeypatch.setattr(crisis, 'turn_stopped', lambda config: main.fought >= 2)
        main.run()
        assert main.fought == 2 and main.config.CrisisRunsToday.Value == 2

    def test_no_key_taken(self, day):
        # The counter may be late: not a second one in this visit, and the record stays open
        main = Main(keys=8, fights=['free'], runs=3, stage='auto')
        main.run()
        assert main.fought == 1 and main.config.CrisisRunsToday.Value == 0
        assert record(day, main).pending()['keys'] == 8
        assert main.delays == [{'server_update': True}]

    def test_over_monday(self, day, monkeypatch):
        # 5 keys come in the fight: nothing can be told, the new day looks again
        main = Main(keys=4, fights=['direct'])
        execute = main.combat_execute

        def crossing():
            execute()
            main.keys[411] += 5
            day['day'], day['week'] = '2027-01-04', '2027-01-04'
            return True
        main.combat_execute = crossing
        main.run()
        assert main.config.CrisisRunsToday.Value == 0
        assert main.delays == [{'minute': 60, 'server_update': True}]
        assert record(day, main).pending() is None

    def test_limit_reached_by_the_record(self, day):
        # A limit of 0 is no limit: 1 of 1 done must not become that
        first = Main(keys=9, fights=['stuck_paid'])
        with pytest.raises(GameStuckError):
            first.run()
        second = again(first, fights=['direct'] * 9)
        second.run()
        assert second.fought == 0 and second.keys[411] == 8


@pytest.mark.parametrize('stage', [STAGE, 'auto'])
class TestOver0400:
    @pytest.fixture(autouse=True)
    def expire(self, day, monkeypatch):
        """The runs of 12-28 are not those of 12-29"""
        def update(row):
            if day['day'] == '2026-12-29' and not day.get('expired'):
                day['expired'], row.Value = True, 0
        monkeypatch.setattr(type(Main().config.CrisisRunsToday), 'update', update)

    def test_the_fight(self, day, stage):
        # 1 of 3 done, the second ends after 04:00: it is the first of the new day, which plans its own soon
        main = Main(keys=8, fights=['direct'] * 5, today=1, runs=3, stage=stage)
        execute = main.combat_execute

        def crossing():
            day['day'] = '2026-12-29'
            return execute()
        main.combat_execute = crossing
        main.run()
        assert main.fought == 1 and main.config.CrisisRunsToday.Value == 1
        assert main.delays == [{'minute': 60, 'server_update': True}]
        assert record(day, main).pending() is None

    def test_the_stage_is_read(self, day, stage):
        main = Main(keys=8, fights=['direct'] * 5, today=2, runs=3, stage=stage)
        stage_set = main.crisis_stage_set

        def crossing(*args, **kwargs):
            day['day'] = '2026-12-29'
            return stage_set(*args, **kwargs)
        main.crisis_stage_set = crossing
        main.run()
        assert main.fought == 0 and main.delays == [{'minute': 60, 'server_update': True}]
        assert record(day, main).pending() is None

    def test_the_record(self, day, stage):
        # 2 of 3 done, the third was cut off after its key and is finished by the next start, over 04:00
        first = Main(keys=8, fights=['stuck_paid'], today=2, runs=3, stage=stage)
        with pytest.raises(GameStuckError):
            first.run()
        second = again(first, fights=['direct'] * 5, runs=3, stage=stage)

        def leftover(*args, **kwargs):
            day['day'] = '2026-12-29'
            return True
        second.combat_leftover = leftover
        second.run()
        # Written now, 3 would be the runs of the new day
        assert second.config.CrisisRunsToday.Value == 2
        assert second.fought == 0 and second.delays == [{'minute': 60, 'server_update': True}]
        third = again(second, fights=['direct'] * 5, runs=3, stage=stage)
        third.run()
        assert third.fought == 3 and third.config.CrisisRunsToday.Value == 3

    def test_no_again(self, day, stage):
        # 再次挑战 after a chest would be a run of yesterday's plan
        main = Main(keys=8, stage=stage)
        main._crisis_day = '2026-12-28'
        main.combat_limit, main.combat_done, main.combat_claim, main.combat_cost = 3, 1, True, 1
        main.combat_resource, main.combat_reserve = 7, 0
        assert main._combat_can_again()
        day['day'] = '2026-12-29'
        assert not main._combat_can_again() and main._crisis_retry


class TestNotes:
    @staticmethod
    def lines(day, main, lang='zh-CN'):
        row = {'day': day['day'], 'level': {}, 'quests': {}, 'tasks': {}}
        return [line for line in undone(main.config, row, lang, current=False, folder=day['folder'])
                if line.startswith(('危机讨伐', 'Crisis', '危機討伐'))]

    @pytest.mark.parametrize('stage', [STAGE, 'auto'])
    def test_price(self, day, price, stage):
        price.extend([3] * 3)
        main = Main(keys=11, fights=['direct'], stage=stage)
        main.run()
        for lang in ('zh-CN', 'en-US', 'ja-JP'):
            line, = self.lines(day, main, lang)
            assert '3' in line and '1' in line
        assert record(day, main).pending() is None
        # A fight after it leaves the line, the next day has none
        later = again(main, fights=['direct'], stage=stage)
        later.run()
        assert later.fought == 1 and len(self.lines(day, later)) == 1
        day['day'] = '2026-12-29'
        assert self.lines(day, later) == []

    def test_no_key_taken(self, day):
        main = Main(keys=8, fights=['free'], stage='auto')
        main.run()
        for lang in ('zh-CN', 'en-US', 'ja-JP'):
            line, = self.lines(day, main, lang)
            assert '8' in line
        # The record is still open beside the note
        assert record(day, main).pending()['keys'] == 8

    def test_nothing_to_tell(self, day):
        main = Main(keys=8, fights=['direct'], stage='auto')
        main.run()
        assert self.lines(day, main) == []


class TestSteady:
    @pytest.mark.parametrize('frames, shown, value', [
        # The picture of the cloud game again is no second reading
        ([5, 5, 5, 5, 5, 5, 5, 5], [8] * 8, None), ([5, 5, 6, 6, 6, 6, 6, 6], [8, 7, 7, 7], None),
        ([5, 5, 6, 7, 7, 7, 7, 7], [8, 8], 8), ([5, 6, 7, 8, 9, 9, 9, 9], [8, None, 8, 8], 8),
        ([5, 6, 7, 8, 8, 8, 8, 8], [8, None, 8, None], None),
        # A phone does not know the time of its picture
        ([None] * 8, [8, 8], 8)])
    def test_new_pictures_only(self, day, frames, shown, value):
        main = Main()
        shown = list(shown)

        def loop(skip_first=True, timeout=None):
            for main.device.frame_time in frames:
                yield
        main.loop = loop
        assert main.steady(lambda: shown.pop(0)) == value


class TestPrice:
    @pytest.mark.parametrize('read, fought, delay', [
        ([1], 1, {'server_update': True}),
        # Misread once
        ([7, 1, 1], 1, {'server_update': True}), ([0, 1, 1], 1, {'server_update': True}),
        # Another price, seen twice: not today
        ([3, 3, 3], 0, {'server_update': True}),
        # No two agree, or nothing is read: only this visit
        ([7, 1, 7, 1, 7, 1, 7, 1, 7, 1], 0, {'minute': 60, 'server_update': True}),
        ([0] * 9, 0, {'minute': 60, 'server_update': True})])
    @pytest.mark.parametrize('stage', [STAGE, 'auto'])
    def test_price(self, day, price, read, fought, delay, stage):
        price.extend(read)
        main = Main(keys=11, fights=['direct'], stage=stage)
        main.run()
        assert main.fought == fought and main.delays == [delay]
        # Not entered: no fight is open
        assert record(day, main).pending() is None

    def test_keys_unreadable_at_the_stage(self, day):
        main = Main(keys=11, fights=['direct'])
        main.shown = [1, 11, 1, 11, 1, 11, 1, 11]
        main.run()
        assert main.fought == 0 and main.delays == [{'minute': 60, 'server_update': True}]


@image('crisis/catalog.webp')
def test_price_on_the_card(main: Crisis):
    main.combat_cost = 1
    assert main.crisis_price_right()


def test_stage_known():
    assert CrisisStage.find(STAGE).cost == (('currency', 411, 1),)
    assert isinstance(KeyRecord('template').file, ConfigFile)
