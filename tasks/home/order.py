from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.order.asset import ORDER_CHECK, ORDER_SUBMIT
from module.ocr.ocr import Digit, DigitCounter
from tasks.base.page import page_home_order
from tasks.home.base import HomeUI

# Home coins at the top right of the order board
OCR_ORDER_COIN = Digit((1075, 24, 1173, 53), name='OCR_ORDER_COIN')
# "订单上限: 8/15", the number of orders on the board
OCR_ORDER_COUNT = DigitCounter((757, 62, 900, 86), name='OCR_ORDER_COUNT')
# The part of the board where a whole card is visible, a submit button outside it is on a clipped card
ORDER_VIEW = (420, 100, 1250, 612)


class HomeOrder(HomeUI):
    def get_order_coin(self, record=True):
        coin = OCR_ORDER_COIN.ocr_single_line(self.device.image)
        if record and coin > 0:
            self.config.HomeCoin.set(coin)
        return coin

    def is_order_submit_at(self, button):
        """
        Returns:
            bool: If a 提交订单 button is still near the position of `button`
        """
        x, y = button.area.center()
        for other in self.iter_order_submit():
            ox, oy = other.area.center()
            if abs(ox - x) < 40 and abs(oy - y) < 40:
                return True
        return False

    def iter_order_submit(self):
        """
        Returns:
            list[ClickButton]: The gold 提交订单 buttons on whole cards, from top to bottom
        """
        buttons = []
        for result in self.match_multi(ORDER_SUBMIT, search=ORDER_VIEW):
            x1, y1, x2, y2 = result.area
            if y1 >= ORDER_VIEW[1] and y2 <= ORDER_VIEW[3]:
                buttons.append(result)
        return buttons

    def order_submit_one(self, button):
        """
        Submit the order of a 提交订单 button and wait until it is gone.

        Pages:
            in: page_home_order
            out: page_home_order
        """
        logger.info(f'Submit order at {button.area}')
        coin = self.get_order_coin(record=False)
        self.device.click(button)
        timeout = Timer(5, count=10).start()
        changed = False
        for _ in self.loop(skip_first=False):
            if timeout.reached():
                logger.warning('Order submit timeout')
                break
            if not self.on_page(page_home_order):
                continue
            if not changed:
                new = self.get_order_coin(record=False)
                if new != coin and new > 0:
                    logger.info(f'Home coin {coin} -> {new}')
                    self.config.HomeCoin.set(new)
                    changed = True
            # the card fades out after the coins change
            if changed and not self.is_order_submit_at(button):
                break
        # Each card has its own button, the same position may be clicked again for another card
        self.device.click_record_clear()

    def order_scroll(self):
        """
        Scroll the board down once.

        Returns:
            bool: If the board moved
        """
        before = self.image_crop(ORDER_VIEW)
        self.device.swipe((980, 536), (980, 250), duration=(0.4, 0.5), name='ORDER_SCROLL')
        for _ in self.loop(timeout=2):
            pass
        after = self.image_crop(ORDER_VIEW)
        diff = float(abs(before.astype(int) - after.astype(int)).mean())
        moved = diff > 5
        logger.attr('OrderScrolled', f'{moved} (diff {diff:.1f})')
        return moved

    def order_submit_all(self):
        """
        Submit every order whose materials are already there, up to HomeOrder.MaxSubmit.

        Pages:
            in: Any
            out: page_home_order
        """
        logger.hr('Home order', level=1)
        limit = self.config.HomeOrder.MaxSubmit
        self.ui_ensure(page_home_order)
        # wait for the board to load
        for _ in self.loop(skip_first=False, timeout=3):
            if self.appear(ORDER_CHECK):
                break
        self.get_order_coin()
        current, _, total = OCR_ORDER_COUNT.ocr_single_line(self.device.image)
        logger.attr('OrderCount', f'{current}/{total}')

        submitted = 0
        scrolls = 0
        for _ in self.loop(skip_first=False):
            if submitted >= limit:
                logger.info(f'Reached the submit limit {limit}')
                break
            if not self.on_page(page_home_order):
                continue
            buttons = self.iter_order_submit()
            if buttons:
                self.order_submit_one(buttons[0])
                submitted += 1
                continue
            # nothing to submit in this view, look further down
            if scrolls >= 3 or not self.order_scroll():
                break
            scrolls += 1

        logger.attr('OrderSubmitted', submitted)
        return submitted
