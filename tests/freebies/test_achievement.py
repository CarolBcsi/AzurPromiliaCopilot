from alasio.testing.screenshot import image

from assets.freebies.asset import ACHIEVEMENT_CHECK, ACHIEVEMENT_REWARD_CHECK, MENU_GOTO_ACHIEVEMENT
from tasks.base.page import page_achievement, page_menu
from tasks.freebies.achievement import OCR_ACHIEVEMENT_POINTS, OCR_ACHIEVEMENT_REWARD
from tasks.freebies.freebies import Freebies


class TestAchievement:
    @image('base/menu.webp')
    def test_menu_entry(self, main: Freebies):
        assert main.ui_get_current_page() == page_menu
        assert main.appear(MENU_GOTO_ACHIEVEMENT)

    @image('freebies/achievement.webp')
    def test_page(self, main: Freebies):
        assert main.ui_get_current_page() == page_achievement
        assert not main.appear(ACHIEVEMENT_REWARD_CHECK)
        # One point short of the milestone of 200: nothing to claim
        assert OCR_ACHIEVEMENT_POINTS.ocr_single_line(main.device.image) == (199, 1, 200)

    @image('freebies/achievement_reward.webp')
    def test_reward_list(self, main: Freebies):
        # The list the chest opens: 100 claimed (checks), 200 not reached, no 领取 anywhere
        assert main.appear(ACHIEVEMENT_REWARD_CHECK)
        assert not main.appear(ACHIEVEMENT_CHECK)
        assert [r for r in OCR_ACHIEVEMENT_REWARD.matched_ocr(main.device.image, '领取') if r.ocr_text == '领取'] == []
