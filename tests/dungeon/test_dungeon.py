import os

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.dungeon.dungeon import DUNGEON_TAB, Dungeon
from tasks.dungeon.keywords import DailyDungeon
from tests.sim import SimDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Clicked(Exception):
    """The first click on a page that stands still"""


class StillDevice(SimDevice):
    """One frame, however often it is looked at; a click ends the test"""

    def __init__(self, clock, file):
        self.frame = image_load(os.path.join(ROOT, 'collection', file))
        super().__init__(clock)

    def render(self):
        return self.frame

    def on_click(self, button):
        raise Clicked(str(button))


def still(clock, file):
    return Dungeon(Config('template'), device=StillDevice(clock, file))


class TestDungeon:
    @image('dungeon/catalog.webp')
    def test_material(self, main: Dungeon):
        dungeon = DailyDungeon.find('DailyDungeon_101')
        assert DUNGEON_TAB.get(main) == 'DailyDungeonTab_1'
        assert main.dungeon_title() == '银光闪闪'
        cards = main.dungeon_cards(dungeon)
        assert {d.cn for d in cards} == {'银光闪闪', '结晶萃取', '千锤百炼'}
        bar = main.dungeon_difficulty_bar(dungeon)
        assert bar.first == (893, 235)
        assert main.difficulty_selected(bar) == 1
        assert main.dungeon_get_cost(dungeon, 2) == 30

    @image('dungeon/catalog_boss.webp')
    def test_boss(self, main: Dungeon):
        dungeon = DailyDungeon.find('DailyDungeon_201')
        assert DUNGEON_TAB.get(main) == 'DailyDungeonTab_2'
        assert main.dungeon_title() == '无惧之战砧'
        names = {d.cn for d in main.dungeon_cards(dungeon)}
        assert {'无惧之战砧', '温和的雷鸣', '林间幻梦'} <= names

    @image('dungeon/catalog_weapon.webp')
    def test_weapon(self, main: Dungeon):
        # 5 difficulties, the bar is shorter
        dungeon = DailyDungeon.find('DailyDungeon_301')
        assert DUNGEON_TAB.get(main) == 'DailyDungeonTab_3'
        bar = main.dungeon_difficulty_bar(dungeon)
        assert abs(bar.first[0] - 915) <= 2
        assert main.difficulty_selected(bar) == 0
        assert main.difficulty_unlocked(bar) == 1
        assert main.dungeon_get_cost(dungeon, 1) == 40


class TestFallback:
    def test_difficulty_lower(self):
        from tasks.dungeon.dungeon import difficulty_lower
        # Two losses per step
        assert [difficulty_lower(n, True, 2) for n in range(6)] == [0, 0, 1, 1, 2, 2]
        assert [difficulty_lower(n, True, 1) for n in range(3)] == [0, 1, 2]
        # Option off: never lower, the task waits for tomorrow after a loss instead
        assert difficulty_lower(5, False, 2) == 0

    def test_lower_difficulty(self, clock):
        main = still(clock, 'dungeon/catalog.webp')
        dungeon = DailyDungeon.find('DailyDungeon_101')
        # II is the highest unlocked and selected
        assert main.dungeon_difficulty_set(dungeon, 'highest') == 2
        assert main.dungeon_difficulty_set(dungeon, 'II') == 2
        # III is not unlocked, II is used
        assert main.dungeon_difficulty_set(dungeon, 'III') == 2
        # Below I there is nothing left
        assert main.dungeon_difficulty_set(dungeon, 'highest', lower=2) is None
        assert main.dungeon_difficulty_set(dungeon, 'I', lower=1) is None
        # One lower than II is I
        with pytest.raises(Clicked, match='DungeonDifficulty_I$'):
            main.dungeon_difficulty_set(dungeon, 'highest', lower=1)

    def test_lower_difficulty_one_unlocked(self, clock):
        # Only I unlocked: no lower difficulty
        main = still(clock, 'dungeon/catalog_weapon.webp')
        dungeon = DailyDungeon.find('DailyDungeon_301')
        assert main.dungeon_difficulty_set(dungeon, 'highest') == 1
        assert main.dungeon_difficulty_set(dungeon, 'highest', lower=1) is None


class TestSelect:
    @image('dungeon/catalog.webp')
    def test_fallback_stage(self, main: Dungeon):
        # Default: the next stage of the same tab
        assert main.dungeon_fallback_stage(DailyDungeon.find('DailyDungeon_101')).cn == '结晶萃取'
        assert main.dungeon_fallback_stage(DailyDungeon.find('DailyDungeon_103')).cn == '银光闪闪'

    def test_select(self, clock):
        main = still(clock, 'dungeon/catalog.webp')
        dungeon = DailyDungeon.find('DailyDungeon_101')
        # No loss: the highest unlocked, II, already selected
        assert main.dungeon_select(dungeon, losses=0) == (dungeon, 2)
        assert main.dungeon_select(dungeon, losses=1) == (dungeon, 2)
        # Two losses: I
        with pytest.raises(Clicked, match='DungeonDifficulty_I$'):
            main.dungeon_select(dungeon, losses=2)

    def test_select_fallback_stage(self, clock):
        main = still(clock, 'dungeon/catalog.webp')
        dungeon = DailyDungeon.find('DailyDungeon_101')
        # Four losses: II and I lost twice each, the next stage of the tab is selected
        with pytest.raises(Clicked, match='OCR_结晶萃取$'):
            main.dungeon_select(dungeon, losses=4)

    @image('dungeon/catalog.webp')
    def test_dungeon_run_chains_grow_when_runs_completed(self, main: Dungeon):
        called = []
        main.config.Dungeon.Stage = 'DailyDungeon_103'
        main.config.DungeonRunsToday.Value = 0
        main.config.DungeonRunsToday.update = lambda: None
        main.config.DungeonLossesToday.update = lambda: None
        main.config.task_call = lambda name, force_call=False: called.append((name, force_call))
        main.config.task_delay = lambda **_kw: None
        main.dungeon_runs_left = lambda: 0 if main.config.DungeonRunsToday.Value > 0 else 2
        main.combat_leftover = lambda: None
        main.dungeon_weekly_reserve = lambda: 0
        main.dungeon_weekly_sync = lambda _dg: None
        main.dungeon_weekly = lambda _dg, _res: True
        main.dungeon_double_drop_run = lambda _dg, _res: None
        main.dungeon_is_auto = lambda: False

        def _manual_run(_dg, _res):
            main.config.DungeonRunsToday.Value = 2
            return 'stamina'

        main.dungeon_run = _manual_run
        main.combat_call_quests = lambda: called.append(('quests', False))
        main.run()
        assert ('quests', False) in called
        assert ('Grow', False) in called


