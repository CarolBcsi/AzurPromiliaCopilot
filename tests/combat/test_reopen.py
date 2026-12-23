"""The way back to the stage of a fight from the world, combat_reopen() of each task that fights with combat()"""
import numpy as np
import pytest
from alasio.testing.screenshot_device import ScreenshotDevice

from module.config.config import Config
from tasks.combat.combat import Combat
from tasks.crisis.crisis import Crisis
from tasks.crisis.keywords import CrisisStage
from tasks.dungeon.dungeon import Dungeon
from tasks.dungeon.keywords import DailyDungeon
from tasks.dungeon.main_quest_clear import MainQuestClear
from tasks.weekly.keywords import WeeklyBoss
from tasks.weekly.weekly import Weekly


@pytest.fixture
def make(monkeypatch):
    def make(cls, task, *steps):
        main = cls(Config('template', task=task), device=ScreenshotDevice(np.zeros((720, 1280, 3), np.uint8)))
        main.steps = []
        monkeypatch.setattr(main, 'ui_ensure', lambda page: main.steps.append(page.name))

        def step(name):
            return lambda *args: main.steps.append((name, *args)) or True
        for name in steps:
            monkeypatch.setattr(main, name, step(name))
        return main
    return make


def test_unknown_way(make):
    assert not make(Combat, 'Dungeon').combat_reopen()


def test_commission(make):
    main = make(Dungeon, 'Dungeon', 'dungeon_stage_set', 'dungeon_difficulty_set')
    assert not main.combat_reopen()
    stage = DailyDungeon.find(101)
    main._dungeon_selected = stage, 'III'
    assert main.combat_reopen()
    assert main.steps == ['page_dungeon_daily', ('dungeon_stage_set', stage), ('dungeon_difficulty_set', stage, 'III')]


def test_main_quest_of_the_week(make):
    main = make(Dungeon, 'Dungeon', 'main_quest_stage_set')
    main._dungeon_selected = DailyDungeon.find(101), 'III'
    main.main_quest_running = True
    assert main.combat_reopen()
    assert main.steps == ['page_main_quest', ('main_quest_stage_set', main.config.Dungeon.WeeklyMainQuest)]


def test_event_stage(make):
    main = make(Dungeon, 'Dungeon', 'event_stage_enter', 'event_stage_select')
    main._dungeon_selected = DailyDungeon.find(101), 'III'
    main.event_stage_running = True
    main._event_stage_selected = 'event', 4
    assert main.combat_reopen()
    assert main.steps == [('event_stage_enter', 'event'), ('event_stage_select', 'event', 4)]


def test_main_quest_card(make):
    main = make(MainQuestClear, 'Dungeon')
    main.main_quest_running = True
    main.main_quest_code = '2-5'
    assert main.combat_reopen()
    assert main.steps == ['page_main_quest']


def test_crisis(make):
    main = make(Crisis, 'Crisis', 'crisis_tier_set', 'crisis_stage_set')
    main.crisis_stage = next(iter(CrisisStage.all()))
    main.crisis_column = {'I': None}
    assert main.combat_reopen()
    assert main.crisis_column == {}
    assert main.steps == ['page_crisis', ('crisis_tier_set', main.crisis_tier), ('crisis_stage_set', main.crisis_stage)]


def test_weekly(make, monkeypatch):
    main = make(Weekly, 'Weekly', 'weekly_boss_set')
    assert not main.combat_reopen()
    boss = next(iter(WeeklyBoss.all()))
    main._weekly_selected = boss, 3
    monkeypatch.setattr(main, 'difficulty_set', lambda bar, name: name)
    assert main.combat_reopen()
    assert main.steps == ['page_weekly_remnant', ('weekly_boss_set', boss)]
    # a lower one than the one fought is another stage
    monkeypatch.setattr(main, 'difficulty_set', lambda bar, name: 'I')
    assert not main.combat_reopen()
