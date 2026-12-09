from alasio.testing.screenshot import image

from assets.base.page.asset import MENU_BACK, MENU_CLOSE
from module.base.button import get_button
from tasks.base.page import page_main, page_menu
from tasks.base.ui import UI
from tasks.login.login import Login


class TestPage:
    @image('base/world_night.webp')
    def test_world_night(self, main: UI):
        assert main.is_in_main()
        assert main.ui_get_current_page() == page_main

    @image('base/world_day.webp')
    def test_world_day(self, main: UI):
        assert main.is_in_main()
        assert main.ui_get_current_page() == page_main

    @image('base/menu.webp')
    def test_menu(self, main: UI):
        assert not main.is_in_main()
        assert main.ui_get_current_page() == page_menu

    @image('combat/result_weekly.webp')
    def test_result_is_not_a_page(self, main: UI):
        assert not main.is_in_main()
        assert not main.ui_page_appear(page_menu)


class TestUnknownPage:
    @image('base/menu_more.webp')
    def test_return_arrow(self, main: UI):
        assert not main.appear(MENU_CLOSE)
        assert main.appear(MENU_BACK)
        # The arrow of this page is at the lower left of the usual spot, the click area follows the match
        x1, y1, x2, y2 = get_button(MENU_BACK).button
        assert 1190 <= x1 and x2 <= 1245 and 25 <= y1 and y2 <= 75

    @image('crisis/catalog_tier3.webp')
    def test_return_arrow_over_scene(self, main: UI):
        # The daytime sky behind the arrow, no template with a baked background matches it
        assert not main.appear(MENU_BACK)
        assert main.match_white(MENU_BACK)
        assert main.handle_ui_back()

    @image('weekly/catalog.webp')
    def test_return_arrow_on_light_page(self, main: UI):
        assert main.handle_ui_back()

    @image('base/world_day.webp')
    def test_no_return_arrow_on_world(self, main: UI):
        assert not main.handle_ui_back()
        assert not main.handle_ui_close()

    @image('freebies/journey_nothing.webp')
    def test_close_x_over_bright_scene(self, main: UI):
        # Bright starry/3D background behind the white top-right X (like 投食点 / 星之旅录 where baked luma < 0.85)
        assert not main.appear(MENU_CLOSE)
        assert main.match_white(MENU_CLOSE)
        assert main.handle_ui_close()

    @image('base/popup_confirm.webp')
    def test_confirm_dialog(self, main: UI):
        assert not main.appear(MENU_CLOSE)
        assert not main.appear(MENU_BACK)
        assert not main.ui_additional(), 'a confirm dialog is only answered where a task expects it'
        assert main.handle_popup_cancel()


class TestPopup:
    @image('base/popup_get_reward.webp')
    def test_get_reward(self, main: UI):
        assert main.handle_reward()
        assert main.ui_additional() is False, 'the interval blocks a second click on the same screenshot'

    @image('base/world_night.webp')
    def test_no_popup_on_world(self, main: UI):
        assert not main.ui_additional()


class TestLogin:
    @image('login/title.webp')
    def test_title(self, main: Login):
        from assets.login.asset import LOGIN_AGE_RATING, LOGIN_START
        assert main.appear(LOGIN_AGE_RATING)
        assert main.appear(LOGIN_START)
        assert not main.is_in_main()

    @image('login/title_2.webp')
    def test_title_without_start_label(self, main: Login):
        from assets.login.asset import LOGIN_AGE_RATING
        assert main.appear(LOGIN_AGE_RATING)


class TestTraining:
    @image('base/training.webp')
    def test_training(self, main: UI):
        # 委托 > 入门训练: its return arrow is not MENU_BACK, the page has its own link back to the commissions
        from assets.training.asset import TRAINING_BACK
        from tasks.base.page import page_commission, page_training
        assert not main.appear(MENU_BACK)
        assert not main.appear(MENU_CLOSE)
        assert main.ui_get_current_page() == page_training
        assert main.appear(TRAINING_BACK)
        assert page_training.links[page_commission] == TRAINING_BACK
