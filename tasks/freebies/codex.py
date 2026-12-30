from alasio.base.timer import Timer
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.freebies.asset import CODEX_CHECK, CODEX_LEVEL_UP, CODEX_REWARD
from tasks.base.page import page_codex
from tasks.base.popup import CLICK_BLANK_CONTINUE, OCR_CLICK_BLANK
from tasks.base.ui import UI


class CodexReward(UI):
    def handle_codex_level_up(self):
        """
        Screen LEVEL UP!! listing the survey levels just claimed, closed by 点击继续
        """
        if self.appear_then_click(CODEX_LEVEL_UP, interval=2):
            return True
        return False

    @cached_property
    def codex_continue_timer(self):
        return Timer(1.8)

    def handle_codex_continue(self):
        """
        On some devices LEVEL UP!! is not CODEX_LEVEL_UP (JP, #65 on 12-29: waited on it until GameStuckError). The
        client there draws in the regular weight of the font of the game, not in the semi-bold one: as large, but the
        Latin letters are narrower, 96 px of 101. Kana and kanji keep their width, so what closes the page is read:
        タップして続ける or 点击继续. The latter stands on other pages too, so it is read here only.

        Returns:
            bool: If clicked
        """
        if self.handle_click_blank():
            return True
        if not self.codex_continue_timer.reached():
            return False
        self.codex_continue_timer.reset()
        text = OCR_CLICK_BLANK.ocr_single_line(self.device.image).replace(' ', '')
        if '点击继续' not in text:  # cn-only: タップして続ける of JP is closed by handle_click_blank() above
            return False
        return bool(self.click_interval(CLICK_BLANK_CONTINUE, interval=2))

    def ui_additional(self):
        if super().ui_additional():
            return True
        if self.handle_codex_level_up():
            return True
        return False

    def codex_claim(self):
        """
        Claim the survey rewards of 星临图志 (调查奖励), the button shows only when there is something.

        Returns:
            bool: If claimed

        Pages:
            in: Any
            out: page_codex
        """
        logger.hr('Kibo codex', level=2)
        self.ui_ensure(page_codex)
        claimed = False
        # The button shows after the cards load
        settle = Timer(2, count=4).start()
        for _ in self.loop():
            if self.handle_codex_level_up():
                settle.reset()
                continue
            if self.handle_reward():
                settle.reset()
                continue
            if not self.appear(CODEX_CHECK):
                self.handle_codex_continue()
                settle.reset()
                continue
            if self.appear_then_click(CODEX_REWARD, interval=3):
                claimed = True
                settle.reset()
                continue
            if settle.reached():
                break
        logger.attr('CodexClaimed', claimed)
        return claimed
