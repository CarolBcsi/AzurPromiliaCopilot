from alasio.testing.screenshot import image

from tasks.weekly.weekly import Weekly


class TestWeekly:
    @image('weekly/catalog.webp')
    def test_catalog(self, main: Weekly):
        assert main.weekly_remain_get() == 3
        from tasks.weekly.keywords import WeeklyBoss
        assert main.weekly_get_cost(WeeklyBoss.find("WeeklyBoss_1"), 1) == 40
        assert main.stamina_read_top() == 35

    @image('weekly/chest.webp')
    def test_chest(self, main: Weekly):
        assert main.weekly_remain_get(chest=True) == 3
        assert main.stamina_read_chest() == 36

    @image('weekly/catalog_low.webp')
    def test_catalog_low(self, main: Weekly):
        from tasks.weekly.keywords import WeeklyBoss
        assert main.weekly_remain_get() == 1
        assert main.stamina_read_top() == 9
        assert main.weekly_boss_set(WeeklyBoss.find('WeeklyBoss_1'))
