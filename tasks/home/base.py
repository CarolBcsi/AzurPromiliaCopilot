from alasio.logger import logger

from assets.home.hub.asset import HARVEST_CHECK, HARVEST_CLOSE, UPGRADE_CHECK
from module.ocr.ocr import DigitCounter
from tasks.base.ui import UI

# Satiety counter above the 奇波餐桌 button of the hub, "550/12400". It is centred, more digits widen it both ways
OCR_HUB_SATIETY = DigitCounter((816, 565, 922, 591), name='OCR_HUB_SATIETY')


class HomeUI(UI):
    def on_page(self, page):
        """
        For the state loops of a chore: whether the screen is on `page`, handling
        the popups when it is not.

        Returns:
            bool: If on the page
        """
        if self.ui_page_appear(page):
            return True
        self.ui_additional()
        return False

    def handle_home_popup(self, interval=2):
        """
        The popups of the homestead: the 收获物品 receipt after collecting and the
        家园等级提升 popup that may follow it.

        Returns:
            bool: If clicked
        """
        if self.appear(HARVEST_CHECK) and self.appear_then_click(HARVEST_CLOSE, interval=interval):
            logger.info('Close harvest receipt')
            return True
        if self.appear_then_click(UPGRADE_CHECK, interval=interval):
            logger.info('Close homestead level up')
            return True
        return False

    def ui_additional(self):
        if self.handle_home_popup():
            return True
        return super().ui_additional()

    def get_hub_satiety(self):
        """
        Pages:
            in: page_home

        Returns:
            tuple[int, int]: (current, capacity), (0, 0) if unreadable
        """
        current, _, total = OCR_HUB_SATIETY.ocr_single_line(self.device.image)
        return current, total

    def record_satiety(self, current, total):
        if total > 0 and current <= total:
            self.config.HomeSatiety.set(current, total)
