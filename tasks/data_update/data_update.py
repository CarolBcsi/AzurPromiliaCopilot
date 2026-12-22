from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Digit
from tasks.base.page import page_bag, page_crisis, page_weekly_remnant
from tasks.crisis.crisis import Crisis
from tasks.kibo.keywords import StarlinkCardKind
from tasks.kibo.stock import BAG_GRID_AREA, CardStockRecord, scan_bag_cards
from tasks.planner.stock import OCR_BAG_UNI
from tasks.weekly.weekly import Weekly

# The two currency pills at the top right of the bag (尤尼 uses OcrBagUni for '1m' >= 1,000,000)
OCR_BAG_CRYSTAL = Digit((915, 24, 1012, 54), name='OCR_BAG_CRYSTAL')


class DataUpdate(Weekly, Crisis):
    def bag_currency_get(self, skip_first_screenshot=True):
        """
        Read 秘虹晶 and 尤尼 and write them to the dashboard.

        Returns:
            tuple[int, int]: (crystal, uni), both 0 if not readable: the dashboard keeps its last values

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
        if not crystal and not uni:
            logger.warning('Currencies of the bag not readable, the dashboard keeps the last ones')
            return crystal, uni
        with self.config.batch_set():
            self.config.Crystal.set(crystal)
            self.config.Uni.set(uni)
        return crystal, uni

    def bag_cards_get(self, wait_stable=True):
        """
        Scan page_bag sub-tab 1 (道具) for starlink card icons and save counts to CardStockRecord.

        Returns:
            dict[int, int]: {common_item_id: count}

        Pages:
            in: page_bag, tab 道具
        """
        if wait_stable:
            self.wait_until_stable(
                ClickButton(BAG_GRID_AREA, name='BAG_GRID'),
                timer=Timer(0.3, count=1),
                timeout=Timer(2, count=4),
            )
        counts = scan_bag_cards(self.device.image)
        names = {c.item: c.cn for c in StarlinkCardKind.instances.values() if c.item}
        logger.attr('BagCards', {names.get(k, k): v for k, v in counts.items() if v > 0})
        record = CardStockRecord.for_config(self.config)
        record.update_counts(counts, full=True)
        record.save()
        return counts

    @alasio_task('DataUpdate')
    def run(self):
        """
        Read what the dashboard shows and no task reads on its way:
        currencies in the bag, stamina and weekly claims on the weekly catalog, keys on the crisis catalog.
        """
        self.combat_leftover()

        self.ui_ensure(page_bag)
        self.bag_currency_get()
        self.bag_cards_get()

        self.ui_ensure(page_weekly_remnant)
        self.stamina_get()
        self.weekly_remain_get()

        self.ui_ensure(page_crisis)
        self.ticket_get(currency=411)
        self.ticket_get(currency=412)

        self.config.task_delay(server_update=True)
