from alasio.base.timer import Timer
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import GET_REWARD, POPUP_CANCEL, POPUP_CONFIRM
from assets.freebies.asset import SIGNIN_CHECK
from module.base.base import ModuleBase
from module.base.button import ClickButton

# Sign-in page 来自星海的礼赠: x centres of the day tiles 01..07
SIGNIN_TILE_X = (347, 444, 541, 639, 736, 833, 931)


class PopupHandler(ModuleBase):
    def handle_reward(self, interval=2):
        """
        The "获得" popup that lists obtained items, closed by clicking the blank area below

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(GET_REWARD, interval=interval):
            return True
        return False

    def handle_popup_confirm(self, interval=2):
        """
        The confirm dialog 提示 with 取消 and 确认, click 确认.
        Call it where a task expects the dialog, e.g. leaving a dungeon.

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(POPUP_CONFIRM, interval=interval):
            return True
        return False

    def handle_popup_cancel(self, interval=2):
        """
        The confirm dialog 提示 with 取消 and 确认, click 取消

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(POPUP_CANCEL, interval=interval):
            return True
        return False

    def signin_ready_tile(self):
        """
        The day tile of the sign-in page that can be claimed today.
        Its number sits on a bright tile and is brown, (235, 228, 221) on average;
        tiles of later days have greenish numbers, (200, 212, 207); claimed tiles are grey, (100, 106, 101).

        Returns:
            ClickButton | None:
        """
        for day, x in enumerate(SIGNIN_TILE_X, start=1):
            r, g, b = self.image_color((x - 14, 550, x + 14, 571))
            if r > 215 and r > g:
                return ClickButton((x - 25, 585, x + 25, 625), name=f'SIGNIN_DAY_{day}')
        return None

    @cached_property
    def signin_settle_timer(self):
        # The highlight of today's tile shows up after the entry animation
        return Timer(1.5, count=3)

    def handle_signin(self):
        """
        The sign-in page 来自星海的礼赠, opened from the events page or by itself
        on the first login after the daily reset. Claim today's tile, then close it.

        Returns:
            bool: If handled
        """
        if not self.appear(SIGNIN_CHECK):
            self.signin_settle_timer.clear()
            return False

        tile = self.signin_ready_tile()
        if tile is not None:
            timer = self.get_interval_timer(tile, interval=3)
            if timer.reached():
                logger.info(f'Sign-in claim {tile}')
                self.device.click(tile)
                timer.reset()
            # Wait for the tile to turn grey
            self.signin_settle_timer.reset()
            return True

        if not self.signin_settle_timer.started():
            self.signin_settle_timer.start()
        if not self.signin_settle_timer.reached():
            return True
        # Nothing to claim, or claimed
        if self.appear_then_click(MENU_CLOSE, interval=3):
            return True
        return False
