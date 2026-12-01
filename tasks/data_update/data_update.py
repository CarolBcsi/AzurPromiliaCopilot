from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.ocr.ocr import Digit
from tasks.base.page import page_bag, page_crisis, page_weekly_remnant
from tasks.crisis.crisis import Crisis
from tasks.weekly.weekly import Weekly

# The two currency pills at the top right of the bag
OCR_BAG_CRYSTAL = Digit((915, 24, 1012, 54), name='OCR_BAG_CRYSTAL')
OCR_BAG_UNI = Digit((1075, 24, 1180, 54), name='OCR_BAG_UNI')


class DataUpdate(Weekly, Crisis):
    def bag_currency_get(self, skip_first_screenshot=True):
        """
        Read 秘虹晶 and 尤尼 and write them to the dashboard.

        Returns:
            tuple[int, int]: (crystal, uni), 0 if not readable

        Pages:
            in: page_bag
        """
        crystal, uni = 0, 0
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=2):
            # The pills fade in with the page
            crystal = OCR_BAG_CRYSTAL.ocr_single_line(self.device.image)
            uni = OCR_BAG_UNI.ocr_single_line(self.device.image)
            if crystal > 0 or uni > 0:
                break
        logger.attr('Crystal', crystal)
        logger.attr('Uni', uni)
        with self.config.batch_set():
            self.config.Crystal.set(crystal)
            self.config.Uni.set(uni)
        return crystal, uni

    @alasio_task('DataUpdate')
    def run(self):
        """
        Read what the dashboard shows and no task reads on its way:
        currencies in the bag, stamina and weekly claims on the weekly catalog, keys on the crisis catalog.
        """
        self.combat_leftover()

        self.ui_ensure(page_bag)
        self.bag_currency_get()

        self.ui_ensure(page_weekly_remnant)
        self.stamina_get()
        self.weekly_remain_get()

        self.ui_ensure(page_crisis)
        self.ticket_get(currency=411)
        self.ticket_get(currency=412)

        self.config.task_delay(server_update=True)
