from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.hub.asset import HOME_CHECK, HOME_COLLECT, HOME_COLLECT_RANCH
from tasks.base.page import page_home
from tasks.home.base import HomeUI


class HomeCollect(HomeUI):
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
