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
