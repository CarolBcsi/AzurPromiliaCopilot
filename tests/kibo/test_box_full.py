"""
A full 奇波小屋. Live 12-25: the toast 奇波小屋已满，请前往整理奇波小屋 was up for a moment after the release, the card
stayed in her hand, and the kibo stayed locked.
"""
import time
from types import SimpleNamespace

import numpy as np
import pytest

from module.config.config import Config
from tasks.combat.boss_catch import BossCatchOutcome
from tasks.combat.boss_daily import BossDaily
from tasks.combat.world_fight import WorldFight
from tasks.world.keywords import WorldBoss
from tasks.kibo import box_full, catch, special_catch
from tasks.kibo.box_full import BOX_FULL_DELAY, BOX_FULL_MINUTES, KiboBoxFull, kibo_box_is_full, kibo_box_room
from tasks.kibo.box_inspector import KiboBoxInspector
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.special import FLASH
from tasks.kibo.special_record import SpecialPlaces
from tests.conftest import MemoryFile
from tests.kibo.test_box import SlowHouses
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_rare import Search
from tests.kibo.test_special import MARKER, Catcher

TOAST_BAR = catch.KiboCatchUI.is_toast_bar
TOAST_TEXT = catch.KiboCatchUI.is_kibo_box_full_toast
SPOT = SimpleNamespace(marker=MARKER, about=(5., 5.), position=(5., 5.), on_rim=False)


@pytest.fixture(autouse=True)
def timers(monkeypatch):
    monkeypatch.setattr(catch, 'Timer', _StubTimer)


@pytest.fixture
def full(kibo_box_file):
    KiboBoxFull(kibo_box_file).add()
    return kibo_box_file


class TestRecord:
    def test_a_sign_counts_for_a_while(self, monkeypatch, kibo_box_file):
        now = time.time()
        for minutes in (*BOX_FULL_MINUTES, BOX_FULL_MINUTES[-1]):
            record = KiboBoxFull(kibo_box_file)
            record.add(now=now)
            assert record.full and record.is_recent(now=now + minutes * 60 - 1)
            assert not record.is_recent(now=now + minutes * 60)
        # The player may have been in the game before APC was started again
        monkeypatch.setattr(box_full, 'STARTED', now + 1)
        assert not record.is_recent(now=now + 2)

    def test_a_catch_ends_it(self, kibo_box_file):
        for signs, caught, left in ((2, False, 2), (2, True, 0)):
            record = KiboBoxFull(kibo_box_file)
            record.signs = 0
            for _ in range(signs):
                record.add()
            record.room(caught=caught)
            record = KiboBoxFull(kibo_box_file)
            # A look at the houses can be wrong: the next sign counts for longer then
            assert (record.full, record.signs) == (False, left)

    def test_nothing_is_written_while_there_is_room(self, kibo_box_file):
        KiboBoxFull(kibo_box_file).room(caught=True)
        KiboBoxFull(kibo_box_file).wait('闪光奇波')
        assert not kibo_box_file.exists() and not kibo_box_is_full(None)


class TestToast:
    @staticmethod
    def ui(image=None):
        ui = catch.KiboCatchUI.__new__(catch.KiboCatchUI)
        ui.device = SimpleNamespace(image=image)
        return ui

    @pytest.mark.parametrize('ground, bar, seen', [
        (200, 0.59, True), (200, 0.93, False), (200, 1., False), (120, 0.59, True),
        # Around it is dark: the text is looked at
        (20, 1., True),
    ])
    def test_bar(self, ground, bar, seen):
        image = np.full((720, 1280, 3), ground, np.uint8)
        image[107:137, 350:950] = int(ground * bar)
        assert TOAST_BAR(self.ui(image)) == seen

    @pytest.mark.parametrize('text, is_full', [
        ('奇波小屋已满,请前往整理奇波小屋', True), ('キボ小屋が満員です。整理を行ってください。', True),
        ('Lv.49库尔克', False), ('', False),
        # That kibo was got
        ('所有奇波小屋已满，该奇波将通过邮件暂存', False),
        ('キボ小屋がすべていっぱいです。このキボはメールに', False),
    ])
    def test_text(self, monkeypatch, text, is_full):
        monkeypatch.setattr(catch, 'Ocr', lambda *args, **kwargs: SimpleNamespace(
            detect_and_ocr=lambda image: [SimpleNamespace(ocr_text=text)]))
        assert TOAST_TEXT(self.ui(np.zeros((720, 1280, 3), np.uint8))) == is_full


class TestCatch:
    def test_the_toast_after_a_release(self, monkeypatch, kibo_box_file):
        ui = _StubCatchUI(aim_rate=80.1, card_counts=(23, 23), locked_seq=[True] * 60)
        looks = []
        monkeypatch.setattr(_StubCatchUI, 'is_toast_bar', lambda self: looks.append(1) or len(looks) == 2)
        monkeypatch.setattr(_StubCatchUI, 'is_kibo_box_full_toast', lambda self: len(looks) == 2)
        assert ui.catch(card='blue', reserve=5, throws=8) == 'box_full'
        # One throw, and it was none: no card used, nothing missed
        assert len(ui.aim_offsets) == 1 and ui.throws_log == [] and ui.exit_calls == 1
        assert ui._stock.counts[1000083] == 23
        assert KiboBoxFull(kibo_box_file).full
        # Known now: star-link mode is not opened again
        ui.in_starlink = False
        assert ui.catch(card='blue', reserve=5, throws=8) == 'box_full'
        assert len(ui.aim_offsets) == 1 and ui.exit_calls == 1

    def test_the_toast_is_looked_for_right_after_the_release_only(self, monkeypatch):
        ui = _StubCatchUI(aim_rate=80.1, card_counts=(23, 23), locked_seq=[False] * 60)
        looks = []
        monkeypatch.setattr(_StubCatchUI, 'is_toast_bar', lambda self: looks.append(1) or False)
        assert ui.catch(card='blue', reserve=5, throws=1) == 'missed'
        assert len(looks) < catch.TOAST_SECONDS

    def test_a_catch_tells_there_is_room(self, monkeypatch, full):
        record = KiboBoxFull(full)
        record.told = 0
        record.save()
        ui = _StubCatchUI(aim_rate=100., card_counts=(23, 22), locked_seq=[False] * 60)
        assert ui.catch(card='blue', reserve=5, throws=1) == 'caught'
        assert not KiboBoxFull(full).full


class TestLook:
    @staticmethod
    def make(clock, monkeypatch, counts, **kwargs):
        device = SlowHouses(clock, monkeypatch, boxes=len(counts), **kwargs)
        device.count = lambda box: counts[box - 1]
        main = KiboBoxInspector(Config('template'), device=device)
        main.box_index = lambda: device.box
        device.screenshot()
        return main, device

    @pytest.mark.parametrize('counts, box, round, free, taps', [
        # The last one fills last: one tap back from the first
        ([30] * 5 + [12], 1, True, True, 1), ([30] * 6, 1, True, False, 6), ([30] * 6, 4, True, False, 6),
        # The arrow stops at the first one
        ([30] * 5 + [12], 3, False, True, None), ([30] * 6, 3, False, False, None), ([29], 1, False, True, 0),
    ])
    def test_ends_at_the_first_free_slot(self, clock, monkeypatch, counts, box, round, free, taps):
        main, device = self.make(clock, monkeypatch, counts, box=box, round=round)
        assert main.box_free_look() is free
        assert taps is None or device.taps == taps

    def test_not_looked_through(self, clock, monkeypatch):
        main, device = self.make(clock, monkeypatch, [30] * 6, box=1)
        main.box_index_still = lambda: None
        assert main.box_free_look() is None

    @pytest.mark.parametrize('free, room, known, signs', [
        (True, True, False, 1), (False, False, True, 2),
        # It could not be looked at: the state stays, and a throw may tell
        (None, True, True, 1),
    ])
    def test_before_a_run(self, monkeypatch, full, free, room, known, signs):
        pages = []
        ui = SimpleNamespace(config=None, device=None, ui_ensure=pages.append)
        ui.ui_goto_main = lambda: pages.append('main')
        monkeypatch.setattr(KiboBoxInspector, '__init__', lambda self, config, device=None: None)
        monkeypatch.setattr(KiboBoxInspector, 'box_free_look', lambda self: free)
        # Just told: no look
        assert not kibo_box_room(ui) and pages == [] and kibo_box_is_full(None)
        record = KiboBoxFull(full)
        record.told -= BOX_FULL_MINUTES[0] * 60
        record.save()
        assert not kibo_box_is_full(None)
        assert kibo_box_room(ui) == room and pages[-1] == 'main'
        record = KiboBoxFull(full)
        assert (record.full, record.signs) == (known, signs)

    def test_a_look_that_is_always_wrong(self, monkeypatch, full):
        ui = SimpleNamespace(config=None, device=None, ui_ensure=lambda page: None, ui_goto_main=lambda: None)
        monkeypatch.setattr(KiboBoxInspector, '__init__', lambda self, config, device=None: None)
        monkeypatch.setattr(KiboBoxInspector, 'box_free_look', lambda self: False)
        rooms = []
        for _ in range(5):
            record = KiboBoxFull(full)
            record.told -= BOX_FULL_MINUTES[-1] * 60
            record.save()
            rooms.append(kibo_box_room(ui))
            # A catch is not refused then
            assert kibo_box_is_full(None) != rooms[-1] and KiboBoxFull(full).full
        assert rooms == [False, True, False, False, True]


class TestTasks:
    @staticmethod
    def places(monkeypatch):
        file = MemoryFile()
        monkeypatch.setattr(SpecialPlaces, 'for_config', classmethod(lambda cls, config: cls(file)))
        return file

    @pytest.fixture(autouse=True)
    def noon(self, monkeypatch):
        monkeypatch.setattr(special_catch, 'server_now', lambda: SimpleNamespace(hour=12, minute=0))

    def test_a_special_kibo_waits(self, monkeypatch, full):
        file = self.places(monkeypatch)
        main = Catcher(Config('template'), '闪光库库尔', ['caught'])
        main.special_face = lambda: None
        assert main.special_run(SPOT) == 'left'
        # Not approached, no card, and that was no try
        assert main.around == [] and main.log == [] and [status for status, _ in main.reports] == ['left']
        assert [row['tries'] for row in SpecialPlaces(file).places] == [0]
        assert KiboBoxFull(full).waiting and not main._special_again

    @pytest.mark.parametrize('result, tries', [('box_full', 0), ('left', 1)])
    def test_a_throw_into_a_full_house_is_no_try(self, monkeypatch, kibo_box_file, result, tries):
        file = self.places(monkeypatch)
        main = Catcher(Config('template'), '闪光库库尔')

        def thrown(marker, kind):
            if result == 'box_full':
                KiboBoxFull(kibo_box_file).add()
            return result

        main.special_catch = thrown
        assert main.special_run(SPOT) == 'left'
        assert main.reports[-1] == ('left', FLASH) and main._special_again == (result == 'left')
        assert [row['tries'] for row in SpecialPlaces(file).places] == [tries]
        assert KiboBoxFull(kibo_box_file).waiting == ('闪光奇波 闪光库库尔' if result == 'box_full' else '')

    def test_nobody_goes_back_to_it(self, monkeypatch, full):
        from tasks.map.world.world import World
        file = self.places(monkeypatch)
        SpecialPlaces(file).add(100000, (5., 5.))
        places = SpecialPlaces(file)
        places.add(100000, (5., 5.))
        places.save()
        ran = []
        monkeypatch.setattr(special_catch.SpecialKiboCatch, 'special_back', lambda self, row: ran.append(row) or 'left')
        for expected in (0, 1):
            main = World(Config('template'), device=SimpleNamespace(image=None, screenshot=lambda: None))
            monkeypatch.setattr(main, '_special_react', lambda run: ran.append('went'), raising=False)
            main.special_go_back()
            assert len(ran) == expected
            KiboBoxFull(full).room()

    @pytest.mark.parametrize('signs, looks', [
        # Just told, the third look, one that could not be made: a 珍迹 is hit first, it is not for proving anything
        (0, None), (2, False), (1, None),
    ])
    def test_kibo_rare(self, monkeypatch, full, signs, looks):
        if signs:
            record = KiboBoxFull(full)
            record.signs, record.told = signs, 0.
            record.save()
        monkeypatch.setattr(KiboBoxInspector, '__init__', lambda self, config, device=None: None)
        monkeypatch.setattr(KiboBoxInspector, 'box_free_look', lambda self: looks)
        main = Search()
        main.ui_ensure = lambda page: None
        delays = []
        main.ui_goto_main = lambda: None
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: delays.append(kwargs))
        main.run()
        assert main.went == [] and main.ran == []
        assert KiboBoxFull(full).full and kibo_box_is_full(None) == (not signs)
        assert delays == [{'minute': BOX_FULL_DELAY, 'server_update': True}]

    @pytest.mark.parametrize('mode, action, hunts', [
        ('codex', 'catch', False), ('farm', 'catch', False), ('planner', 'catch', False),
        # That one fights for drops, no card
        ('farm', 'hunt', True),
    ])
    def test_kibo_catch(self, monkeypatch, full, mode, action, hunts):
        main = KiboCatch(Config('template'), device=SimpleNamespace(image=None))
        main.config.override(KiboCatch_Mode=mode, KiboCatch_FarmAction=action)
        delays, ran = [], []
        for name in ('map_level_restore', 'ui_goto_main'):
            monkeypatch.setattr(main, name, lambda: None)
        monkeypatch.setattr(main, 'kibo_farm_run', lambda: ran.append('farm'))
        monkeypatch.setattr(main, 'kibo_hunt', lambda need: ran.append('hunt'))
        monkeypatch.setattr(main.config, 'task_delay', lambda **kwargs: delays.append(kwargs))
        main.run()
        assert ran == (['farm'] if hunts else [])
        assert delays == ([] if hunts else [{'minute': BOX_FULL_DELAY, 'server_update': True}])

    @pytest.mark.parametrize('known', [True, False])
    def test_a_boss_of_the_day_is_beaten_for_its_drops(self, monkeypatch, kibo_box_file, known):
        if known:
            KiboBoxFull(kibo_box_file).add()
        main = BossDaily.__new__(BossDaily)
        main.config, calls = Config('template'), []
        main.kibo_follower_away = lambda: None
        main.farm_boss_spot = lambda *args: calls.append('catch') or BossCatchOutcome(status='box_full')
        main.field_fight = lambda **kwargs: calls.append(kwargs['shiny_action']) or 'win'
        main.field_boss_result = lambda result, boss: result
        spot = SimpleNamespace(boss=WorldBoss.instances[1001004], detail='森彩灵蝶')
        assert main.boss_daily_fight_spot(spot, 'catch_then_kill', 2, None, 'boss', 5, 5).status == 'died'
        # A special one is left alone as ever
        assert calls == ([] if known else ['catch']) + ['abort']

    def test_a_boss_is_not_weakened(self, full):
        main = WorldFight.__new__(WorldFight)
        main.config = Config('template')
        main.field_must_leave = lambda boss=None: False
        main.field_fight = lambda **kwargs: pytest.fail('hit')
        assert main.boss_weaken_and_catch(WorldBoss.instances[1001004]).status == 'box_full'
