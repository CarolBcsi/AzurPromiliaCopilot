import os

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.weekly.weekly import WEEKLY_DIFFICULTY, Weekly
from tests.sim import SimDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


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
