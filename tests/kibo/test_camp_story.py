"""Camps that stand only from a step of the main story on, and stops of kibo that fly nobody looked up at"""
import os
import time
from types import SimpleNamespace

import numpy as np
import pytest

from alasio.testing.screenshot_device import ScreenshotDevice

from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.kibo.camp_story import (
    CampStory, camp_conditions, condition_at, condition_species, conditions_at, quest_name)
from tasks.kibo.collect import collect_stops
from tasks.kibo.farm import FarmState
from tasks.kibo.high import forget_high
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.target import HIGH_LOOK, LOOK, KiboSpotLog

VALLEY, LATE = '12045#106022#11', '12045#102035#21'
BEAST, EAGLE = KiboSpecies.find('磐甲兽'), KiboSpecies.find('火烈鹰')
NOW = 1_798_000_000.
# With the condition: 钻山蜥, 火烈鹰. Without: 焰火雀/火烈鹰
LIZARD, NEST, FREE = (94.5, 597.3), (-158.8, 334.7), (385, -128.8)


def says(answer):
    return lambda condition: answer


def visit(position, found=False, ago=60.):
    return 100000, position, found, NOW - ago


class TestData:
    def test_the_conditions(self):
        assert condition_at(100000, LIZARD) == condition_at(100000, NEST) == VALLEY and not condition_at(100000, FREE)
        assert {c for plane in (100000, 101000) for _, c in camp_conditions(plane)} == {'', VALLEY, LATE}
        assert quest_name(VALLEY) == '约定的夙愿之星' and quest_name('2007#1') == '2007#1'

    def test_one_with_a_free_camp_beside_it(self):
        # 叶冠驼/木灵苞, one camp of each kind
        assert conditions_at(100000, (-48, 573)) == {'', VALLEY} and not condition_at(100000, (-48, 573))

    def test_who_proves_it(self):
        assert BEAST.id in condition_species()[VALLEY] and EAGLE.id not in condition_species()[VALLEY]


class TestClosed:
    @pytest.mark.parametrize('done, fresh, empty, closed', [
        (True, True, 9, False),
        # The story says no, read today
        (False, True, 0, True),
        # Read long ago: the player may have gone on by hand, one place a day tells
        (False, False, 0, False), (False, False, 1, True),
        # Never read: two
        (None, True, 0, False), (None, True, 1, False), (None, True, 2, True),
    ])
    def test_by_the_story(self, done, fresh, empty, closed):
        story = CampStory(says(done), visits=[visit(p) for p in (LIZARD, NEST, LIZARD)[:empty]], fresh=fresh, now=NOW)
        if empty == 9:
            story.empty = {VALLEY: 9}
        assert story.is_closed(VALLEY) == closed and not story.is_closed('')

    def test_what_showed_something_is_open(self):
        for answer in (False, None):
            assert not CampStory(says(answer), [visit(LIZARD, found=True, ago=1e6), visit(NEST), visit(NEST)],
                                 now=NOW).is_closed(VALLEY)
            assert not CampStory(says(answer), counts={BEAST.id: 1}).is_closed(VALLEY)
        # It has camps without the condition, or was never caught
        for counts in ({EAGLE.id: 5}, {BEAST.id: 0}):
            assert CampStory(says(False), counts=counts).is_closed(VALLEY)

    def test_a_kibo_beside_a_free_camp_proves_nothing(self):
        assert CampStory(says(False), [visit((-48, 573), found=True)], now=NOW).is_closed(VALLEY)

    def test_empty_places_of_yesterday(self):
        assert not CampStory(says(None), [visit(LIZARD, ago=90000), visit(NEST, ago=90000)], now=NOW).is_closed(VALLEY)
        # NOW is 12:26: the day begins at 04:00, a task that comes at 04:00 looks again
        four = 8 * 3600 + 26 * 60 + 40
        for ago, closed in ((four - 60, True), (four + 60, False)):
            assert CampStory(says(False), [visit(LIZARD, ago=ago)], fresh=False, now=NOW).is_closed(VALLEY) == closed
        # Nor empty ones without the condition
        assert not CampStory(says(None), [visit(FREE), visit(FREE)], now=NOW).is_closed(VALLEY)


def test_what_is_left_out(monkeypatch):
    lines = []
    monkeypatch.setattr('tasks.kibo.camp_story.logger.info', lines.append)
    stops = collect_stops({BEAST.id, EAGLE.id})
    kept = CampStory(says(False)).open(stops)
    assert {s.position for s in kept} >= {(460.6, -87.1), FREE} and NEST not in {s.position for s in kept}
    assert not any(BEAST.id in s.wants for s in kept)
    assert len(lines) == 1 and '约定的夙愿之星' in lines[0] and f' {len(stops) - len(kept)} ' in lines[0]
    assert CampStory(says(True)).open(stops) == stops and len(lines) == 1
    # A boss has a rule of its own
    boss = SimpleNamespace(kind='boss', plane=100000, position=NEST)
    assert CampStory(says(False)).open([boss], tell=False) == [boss]


class TestConfig:
    @pytest.fixture
    def config(self, tmp_path, monkeypatch):
        load = ConfigFile.__init__
        monkeypatch.setattr(ConfigFile, '__init__', lambda self, config, name, version=1, folder=None: load(
            self, config, name, version, str(tmp_path)))
        return SimpleNamespace(config_name='t')

    def test_from_the_files(self, config, monkeypatch):
        monkeypatch.setattr('tasks.kibo.camp_story.story_condition', lambda config: says(None))
        now = NOW

        def is_closed():
            return CampStory.for_config(config, now=now).is_closed(VALLEY)

        assert not is_closed()
        ConfigFile(config, 'kibo_collect').save({
            'look': LOOK, 'high': HIGH_LOOK, 'learned': {'fight:100000:94,597': [3, 0], 'boss:12': [1, 0]},
            'looked': {'fight:100000:94,597': now - 60}})
        assert not is_closed()
        # 火烈鹰, nobody looked up there in 0.4.65
        for high, closed in ((2, False), (HIGH_LOOK, True)):
            ConfigFile(config, 'kibo').save({'look': LOOK, 'high': high, 'spots': {
                '100000:6101364': {'caught': 0, 'seen': 0, 'position': list(NEST), 'visits': 1,
                                   'visit_time': now - 60}}})
            assert is_closed() == closed
        ConfigFile(config, 'kibo_farm').save({
            'look': LOOK, 'high': HIGH_LOOK, 'learned': {'fight:500053:100000:94,597': [4, 1]}})
        assert not is_closed()

    @pytest.mark.parametrize('answer', [False, None])
    def test_the_farm_waits_for_the_next_day(self, config, monkeypatch, answer):
        task = KiboCatch(config=Config('template', task='KiboCatch'),
                         device=ScreenshotDevice(np.zeros((720, 1280, 3), dtype=np.uint8)))
        delays = []
        monkeypatch.setattr(task.config, 'task_delay', lambda **kwargs: delays.append(kwargs))
        monkeypatch.setattr(task, 'ui_goto_main', lambda: None)
        monkeypatch.setattr(task.config.KiboCatch, 'FarmSpecies', KiboSpecies.find('风灵苞').name)
        monkeypatch.setattr(task.config.KiboCatch, 'FarmRotation', False)
        state = CampStory(says(answer), [visit(LIZARD), visit(NEST)], now=NOW)
        monkeypatch.setattr(CampStory, 'for_config', lambda config: state)
        monkeypatch.setattr(FarmState, 'save', lambda self: None)
        task.kibo_farm_run()
        assert delays == [{'server_update': True}]

    @pytest.mark.parametrize('ago, closed', [(60, True), (90000, False)])
    def test_how_old_the_story_is(self, config, monkeypatch, ago, closed):
        monkeypatch.setattr('tasks.kibo.camp_story.story_condition', lambda config: says(False))
        file = ConfigFile(config, 'story')
        file.save({'quest': 106010})
        os.utime(file.file, (time.time() - ago,) * 2)
        assert CampStory.for_config(config).is_closed(VALLEY) == closed


class TestFlying:
    def test_the_blind_visits_are_forgotten(self):
        learned = {
            # 火烈鹰, of the collection and of the farm, one that was seen now and then; no kibo that flies
            'fight:100000:385,-129': [3, 0], 'fight:100000:-159,335': [5, 1], 'fight:500158:100000:385,-129': [4, 0],
            'fight:100000:94,597': [3, 1], 'boss:12': [2, 0]}
        forget_high(learned)
        assert learned == {'fight:100000:-159,335': [1, 1], 'fight:100000:94,597': [3, 1], 'boss:12': [2, 0]}

    def test_only_once(self, tmp_path):
        file = ConfigFile('t', 'kibo_collect', folder=str(tmp_path))
        # 0.4.65
        file.save({'look': LOOK, 'high': 2, 'learned': {'fight:100000:385,-129': [3, 0]}})
        state = FarmState(file)
        assert not state.learned
        state.learned = {'fight:100000:385,-129': [1, 0]}
        state.save()
        assert FarmState(file).learned == {'fight:100000:385,-129': [1, 0]} and file.load()['high'] == HIGH_LOOK

    def test_the_log_of_kibocatch(self, tmp_path):
        file = ConfigFile('t', 'kibo', folder=str(tmp_path))
        file.save({'look': LOOK, 'high': 2, 'spots': {
            key: {'caught': 0, 'seen': 0, 'position': list(position), 'visits': 3}
            for key, position in (('100000:1', FREE), ('100000:2', LIZARD))}})
        assert [entry['visits'] for entry in KiboSpotLog(file).spots.values()] == [0, 3]
