from alasio.testing.screenshot import image

from assets.freebies.asset import EVENT_GOTO_SIGNIN, MAIL_CLAIM_ALL, MENU_GOTO_EVENT, MENU_GOTO_MAIL, SIGNIN_CHECK
from tasks.base.page import page_event, page_mail, page_menu
from tasks.freebies.freebies import Freebies


class TestMail:
    @image('freebies/mail.webp')
    def test_mail(self, main: Freebies):
        assert main.ui_get_current_page() == page_mail
        assert main.appear(MAIL_CLAIM_ALL)

    @image('freebies/mail_claimable.webp')
    def test_mail_claimable(self, main: Freebies):
        assert main.ui_get_current_page() == page_mail
        assert main.appear_then_click(MAIL_CLAIM_ALL)
        assert str(main.device.clicks[-1]) == 'MAIL_CLAIM_ALL'

    @image('base/menu.webp')
    def test_menu_entries(self, main: Freebies):
        assert main.ui_get_current_page() == page_menu
        assert main.appear(MENU_GOTO_MAIL)
        assert main.appear(MENU_GOTO_EVENT)


class TestSignIn:
    @image('freebies/event.webp')
    def test_event(self, main: Freebies):
        assert main.ui_get_current_page() == page_event
        assert main.appear(EVENT_GOTO_SIGNIN)
        assert not main.appear(SIGNIN_CHECK)

    @image('freebies/signin_ready.webp')
    def test_signin_ready(self, main: Freebies):
        assert main.appear(SIGNIN_CHECK)
        tile = main.signin_ready_tile()
        assert tile is not None
        assert tile.name == 'SIGNIN_DAY_5'
        # Claim the tile, the sign-in page is a popup at login
        assert main.ui_additional()
        assert str(main.device.clicks[-1]) == 'SIGNIN_DAY_5'

    @image('freebies/signin_claimed.webp')
    def test_signin_claimed(self, main: Freebies):
        assert main.appear(SIGNIN_CHECK)
        assert main.signin_ready_tile() is None
        assert not main.ui_page_appear(page_event)
        # Nothing to claim: wait for the highlight of today's tile to show, then close
        assert main.handle_signin()
        assert not main.device.clicks

    @image('freebies/login_reward.webp')
    def test_login_reward(self, main: Freebies):
        # Monthly card reward after the daily reset, an ordinary 获得 popup
        assert main.handle_reward()
        assert not main.appear(SIGNIN_CHECK)
