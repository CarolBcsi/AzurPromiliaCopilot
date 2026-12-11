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


class TestWeeklyJP:
    @image('weekly/jp_boss_page.webp')
    def test_selected_boss_in_japanese(self, main: Weekly):
        from module.base.lang import set_game_lang
        from tasks.weekly.keywords import WeeklyBoss
        set_game_lang('jp')
        try:
            # 暗焰兽 is シャドウブレイズ, already the boss of the page
            assert main.weekly_boss_set(WeeklyBoss.find('暗焰兽'), skip_first_screenshot=False)
        finally:
            set_game_lang('cn')
