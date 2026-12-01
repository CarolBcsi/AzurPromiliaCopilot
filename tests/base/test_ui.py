from alasio.testing.screenshot import image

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
