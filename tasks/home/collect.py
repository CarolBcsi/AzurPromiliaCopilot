from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.home.hub.asset import HOME_CHECK, HOME_COLLECT, HOME_COLLECT_RANCH
from module.base.words import has_any_word
from module.ocr.ocr import Ocr
from tasks.base.page import page_home
from tasks.home.base import HomeUI

# Text of the dialog 上限已满 over the hub, two lines:
# 部分元素微粒存储上限已满，是否仍要领取？ / 只能领取未达到存储上限的元素微粒
OCR_COLLECT_DIALOG = Ocr((380, 320, 900, 385), name='OCR_COLLECT_DIALOG')


class HomeCollect(HomeUI):
    def handle_particle_cap(self, interval=2):
        """
        The dialog 上限已满 after clicking a basket while an element particle is at its hold limit (issue #54).
        确认 collects everything else and leaves the particles at the limit in the basket; 取消 would collect
        nothing and meet the same dialog on every run.

        Returns:
            bool: If clicked
        """
        if not self.appear(POPUP_CONFIRM, interval=interval):
            return False
        text = ''.join(result.ocr_text for result in OCR_COLLECT_DIALOG.detect_and_ocr(self.device.image))
        if not has_any_word(text, '微粒', '上限'):
            return False
        logger.warning('Some element particles are at their hold limit, collect the rest')
        self.device.click(POPUP_CONFIRM)
        return True

    def collect_basket(self, basket):
        """
        Click a collect basket of the hub and close what it opens.

        Args:
            basket: HOME_COLLECT or HOME_COLLECT_RANCH

        Returns:
            bool: If anything was collected

        Pages:
            in: page_home
            out: page_home
        """
        logger.hr(f'Collect {basket.name}', level=2)
        collected = False
        clicked = False
        # The basket pops in a moment after the hub opens
        missing_timer = Timer(2, count=4)
        # The basket is always there, nothing to collect if no receipt comes up shortly after the click
        empty_timer = Timer(3, count=6)
        # A level up popup may follow the receipt after a short animation
        confirm_timer = Timer(1.5, count=3)
        self.interval_clear(basket)
        for _ in self.loop(skip_first=False):
            if clicked and self.handle_particle_cap():
                continue
            if self.handle_home_popup():
                if clicked:
                    collected = True
                confirm_timer.clear()
                continue
            if not self.appear(HOME_CHECK):
                confirm_timer.clear()
                if self.ui_additional():
                    continue
                continue
            # On the hub
            if collected:
                if not confirm_timer.started():
                    confirm_timer.start()
                if confirm_timer.reached():
                    logger.info('Collected')
                    break
                continue
            if clicked:
                if not empty_timer.started():
                    empty_timer.start()
                if empty_timer.reached():
                    logger.info('Nothing to collect')
                    break
                continue
            if self.appear_then_click(basket, interval=3):
                clicked = True
                continue
            if not missing_timer.started():
                missing_timer.start()
            if missing_timer.reached():
                logger.info(f'No {basket.name} on the hub')
                break
        return collected

    def collect_all(self):
        """
        Pages:
            in: Any
            out: page_home
        """
        logger.hr('Home collect', level=1)
        self.ui_ensure(page_home)
        self.collect_basket(HOME_COLLECT)
        self.collect_basket(HOME_COLLECT_RANCH)
