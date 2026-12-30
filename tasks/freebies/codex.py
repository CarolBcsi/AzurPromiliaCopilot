from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import CODEX_CHECK, CODEX_LEVEL_UP, CODEX_REWARD
from tasks.base.page import page_codex
from tasks.base.ui import UI


class CodexReward(UI):
    def handle_codex_level_up(self):
        """
        Screen LEVEL UP!! listing the survey levels just claimed, closed by 点击继续
        """
        if self.appear_then_click(CODEX_LEVEL_UP, interval=2):
            return True
        return False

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
                # LEVEL UP!! in another size of the JP font (#65, 12-29: waited here until GameStuckError), what closes
                # the screen is read then
                self.handle_click_blank()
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
