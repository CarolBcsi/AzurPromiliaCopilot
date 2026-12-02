from alasio.testing.screenshot import image

from tasks.dungeon.dungeon import DUNGEON_TAB, Dungeon
from tasks.dungeon.keywords import DailyDungeon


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

    def test_start_from_last_win(self):
        from types import SimpleNamespace

        def losses(today, start, fallback=True):
            config = SimpleNamespace(DungeonLossesToday=SimpleNamespace(Value=today),
                                     Dungeon=SimpleNamespace(FallbackStart=start, Fallback=fallback))
            return Dungeon.dungeon_losses(SimpleNamespace(config=config))

        # Yesterday won after II and I were lost twice each (FallbackLosses 2): the settings get one try,
        # the first loss goes on with the fallback stage, a loss there with its next difficulty
        assert [losses(n, 4) for n in range(4)] == [0, 4, 5, 6]
        # The settings won last time, or the option is off: the losses of today only
        assert [losses(n, 0) for n in range(4)] == [0, 1, 2, 3]
        assert losses(1, 4, fallback=False) == 1

    @image('dungeon/catalog.webp')
    def test_lower_difficulty(self, main: Dungeon):
        import pytest
        from alasio.testing.screenshot_device import ScreenshotNotProvided
        dungeon = DailyDungeon.find('DailyDungeon_101')
        # II is the highest unlocked and selected
        assert main.dungeon_difficulty_set(dungeon, 'highest') == 2
        assert main.dungeon_difficulty_set(dungeon, 'II') == 2
        # III is not unlocked, II is used
        assert main.dungeon_difficulty_set(dungeon, 'III') == 2
        # Below I there is nothing left
        assert main.dungeon_difficulty_set(dungeon, 'highest', lower=2) is None
        assert main.dungeon_difficulty_set(dungeon, 'I', lower=1) is None
        # One lower than II is I: click it, the next screenshot confirms
        with pytest.raises(ScreenshotNotProvided):
            main.dungeon_difficulty_set(dungeon, 'highest', lower=1)
        assert str(main.device.clicks[-1]) == 'DungeonDifficulty_I'

    @image('dungeon/catalog_weapon.webp')
    def test_lower_difficulty_one_unlocked(self, main: Dungeon):
        # Only I unlocked: no lower difficulty
        dungeon = DailyDungeon.find('DailyDungeon_301')
        assert main.dungeon_difficulty_set(dungeon, 'highest') == 1
        assert main.dungeon_difficulty_set(dungeon, 'highest', lower=1) is None


class TestSelect:
    @image('dungeon/catalog.webp')
    def test_fallback_stage(self, main: Dungeon):
        # Default: the next stage of the same tab
        assert main.dungeon_fallback_stage(DailyDungeon.find('DailyDungeon_101')).cn == '结晶萃取'
        assert main.dungeon_fallback_stage(DailyDungeon.find('DailyDungeon_103')).cn == '银光闪闪'

    @image('dungeon/catalog.webp')
    def test_select(self, main: Dungeon):
        import pytest
        from alasio.testing.screenshot_device import ScreenshotNotProvided
        dungeon = DailyDungeon.find('DailyDungeon_101')
        # No loss: the highest unlocked, II, already selected
        stage, difficulty = main.dungeon_select(dungeon, losses=0)
        assert stage == dungeon and difficulty == 2
        assert main.dungeon_select(dungeon, losses=1) == (dungeon, 2)
        # Two losses: I
        with pytest.raises(ScreenshotNotProvided):
            main.dungeon_select(dungeon, losses=2)
        assert str(main.device.clicks[-1]) == 'DungeonDifficulty_I'

    @image('dungeon/catalog.webp')
    def test_select_fallback_stage(self, main: Dungeon):
        import pytest
        from alasio.testing.screenshot_device import ScreenshotNotProvided
        dungeon = DailyDungeon.find('DailyDungeon_101')
        # Four losses: II and I lost twice each, the next stage of the tab is selected
        with pytest.raises(ScreenshotNotProvided):
            main.dungeon_select(dungeon, losses=4)
        assert str(main.device.clicks[-1]) == 'OCR_结晶萃取'
