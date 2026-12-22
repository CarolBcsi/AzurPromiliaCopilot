from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.redeem.asset import (
    MENU_GOTO_SETTINGS, REDEEM_CHECK, REDEEM_ENTER, REDEEM_INPUT_EMPTY, SETTINGS_ACCOUNT_ON, SETTINGS_CHECK,
    SETTINGS_GOTO_ACCOUNT)
from tasks.base.page import page_menu, page_settings
from tasks.redeem.codes import INVALID, REDEEMED, USED, result_match, same_code
from tasks.redeem.redeem import OCR_REDEEM_FIELD, OCR_REDEEM_RESULT, Redeem


class TestSettings:
    @image('base/menu.webp')
    def test_menu(self, main: Redeem):
        assert main.ui_get_current_page() == page_menu
        assert main.appear(MENU_GOTO_SETTINGS)

    @image('redeem/settings.webp')
    def test_settings(self, main: Redeem):
        # The first tab 控制, the settings always open there
        assert main.ui_get_current_page() == page_settings
        assert not main.appear(SETTINGS_ACCOUNT_ON)
        assert main.appear(SETTINGS_GOTO_ACCOUNT)
        assert not main.appear(REDEEM_ENTER)

    @image('redeem/settings_account.webp')
    def test_settings_account(self, main: Redeem):
        assert main.ui_get_current_page() == page_settings
        assert main.appear(SETTINGS_ACCOUNT_ON)
        assert not main.appear(SETTINGS_GOTO_ACCOUNT)
        assert main.appear(REDEEM_ENTER)

    @image('redeem/settings_account_wide.webp')
    def test_settings_account_wide(self, main: Redeem):
        # 12-22: five tabs instead of six, 账户 further left
        assert main.ui_get_current_page() == page_settings
        assert main.appear(SETTINGS_ACCOUNT_ON)
        assert not main.appear(SETTINGS_GOTO_ACCOUNT)


class TestDialog:
    @image('redeem/dialog_empty.webp')
    def test_empty(self, main: Redeem):
        assert main.is_redeem_input()
        assert main.appear(REDEEM_INPUT_EMPTY)
        assert main.appear(POPUP_CONFIRM) and main.appear(POPUP_CANCEL)
        # Over the settings, the dialog is not a page
        assert not main.appear(SETTINGS_CHECK)
        assert not main.ui_additional(), 'a dialog with 确认 is never answered by the popup handlers'

    @image('redeem/dialog_typed.webp')
    def test_typed(self, main: Redeem):
        assert main.is_redeem_input()
        assert not main.appear(REDEEM_INPUT_EMPTY)

    @image('redeem/dialog_wrong.webp')
    def test_wrong_text(self, main: Redeem):
        # The Ctrl+A of the cloud client left its "a" in the field
        assert main.is_redeem_input() and not main.appear(REDEEM_INPUT_EMPTY)
        text = OCR_REDEEM_FIELD.ocr_single_line(main.device.image)
        assert same_code(text, 'aLSXYFULI') and not same_code(text, 'LSXYFULI')


class TestResult:
    @staticmethod
    def result(main):
        assert main.appear(REDEEM_CHECK)
        assert not main.is_redeem_input()
        assert main.appear(POPUP_CONFIRM)
        assert not main.appear(POPUP_CANCEL)
        message = OCR_REDEEM_RESULT.ocr_single_line(main.device.image)
        return message, result_match(message)

    @image('redeem/result_redeemed.webp')
    def test_redeemed(self, main: Redeem):
        message, result = self.result(main)
        assert message == '兑换成功,请前往邮件查看奖励'
        assert result is REDEEMED

    @image('redeem/result_invalid.webp')
    def test_invalid(self, main: Redeem):
        message, result = self.result(main)
        assert message == '兑换码不存在'
        assert result is INVALID

    @image('redeem/result_used.webp')
    def test_used(self, main: Redeem):
        # The code was redeemed on this account before
        message, result = self.result(main)
        assert message == '兑换码已超过可兑换次数'
        assert result is USED
