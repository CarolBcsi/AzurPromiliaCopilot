from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.order.asset import ORDER_CHECK, ORDER_MATERIAL, ORDER_SUBMIT
from module.base.button import ClickButton
from module.ocr.ocr import Digit, DigitCounter, Ocr
from tasks.base.page import page_home_order
from tasks.home.base import HomeUI
from tasks.home.keywords import HomeOrder as OrderKeyword
from tasks.home.ocr import NeedCounter

# Home coins at the top right of the order board
OCR_ORDER_COIN = Digit((1075, 24, 1173, 53), name='OCR_ORDER_COIN')
# "订单上限: 8/15", the number of orders on the board
OCR_ORDER_COUNT = DigitCounter((757, 62, 900, 86), name='OCR_ORDER_COUNT')
# The part of the board where a whole card is visible, a submit button outside it is on a clipped card
ORDER_VIEW = (420, 100, 1250, 612)
# Pitch of the cards on the board, in rows and columns; the label 提交材料 of the first card at the top
ORDER_ROW = 330
ORDER_COLUMN = 202
ORDER_FIRST = (502, 266)


class HomeOrder(HomeUI):
    def order_cards(self):
        """
        The cards in view whose title and counter are whole.

        Returns:
            list[tuple[int, int, OrderKeyword, int, int]]: (x, y) of the label 提交材料, the order, have, need
        """
        image = self.device.image
        cards = []
        for label in self.match_multi(ORDER_MATERIAL, search=ORDER_VIEW):
            x, y = label.area[:2]
            if y - 38 < ORDER_VIEW[1] or y + 84 > ORDER_VIEW[3]:
                continue
            title = Ocr((x - 40, y - 38, x + 95, y - 14), name='OCR_ORDER_TITLE').ocr_single_line(image)
            # titles repeat for each faction, with the same need
            order = OrderKeyword.find_ocr(title)
            if order is None:
                logger.warning(f'Unknown order card at {(x, y)}: {title}')
                continue
            # "0/70" on the ring of the material, a plain read takes the slash for a 1
            have, _, need = NeedCounter((x - 15, y + 60, x + 70, y + 84), needs=[order.needs[0][2]],
                                        name='OCR_ORDER_COUNTER').ocr_single_line(image)
            if need != order.needs[0][2]:
                logger.warning(f'Unreadable counter of {title} at {(x, y)}: {have}/{need}')
                continue
            cards.append((x, y, order, have, need))
        return cards

    def order_drag(self, down=True):
        """
        Drag the board by less than a row of cards, so the cards can be told apart after it.

        Args:
            down (bool): True to see the cards below, False to go back towards the top

        Returns:
            int: How far the cards moved, 0 at the end of the board
        """
        before = [b.area[1] for b in self.match_multi(ORDER_MATERIAL, search=ORDER_VIEW)]
        if down:
            self.device.drag((980, 520), (980, 270), name='ORDER_DRAG')
        else:
            self.device.drag((980, 270), (980, 520), name='ORDER_DRAG_UP')
        self.wait_until_stable(ClickButton(ORDER_VIEW, name='ORDER_VIEW'))
        after = [b.area[1] for b in self.match_multi(ORDER_MATERIAL, search=ORDER_VIEW)]
        if not before or not after:
            return 0
        # the labels sit on a lattice of ORDER_ROW
        moved = (before[0] - after[0]) % ORDER_ROW
        if moved > ORDER_ROW - 10:
            moved = 0
        logger.attr('OrderDragged', moved)
        return moved

    def order_demands(self):
        """
        Every order of the board and what it still misses, read from the top of the board to its end.

        Returns:
            list[tuple[OrderKeyword, int, int]]: (order, have, need)

        Pages:
            in: page_home_order
            out: page_home_order, at the end
        """
        # submitting orders leaves the board where it was dragged to
        for _ in range(8):
            if not self.order_drag(down=False):
                break
        cards = {}
        offset = 0
        for _ in range(8):
            for x, y, order, have, need in self.order_cards():
                cell = (round((y + offset - ORDER_FIRST[1]) / ORDER_ROW), round((x - ORDER_FIRST[0]) / ORDER_COLUMN))
                cards[cell] = (order, have, need)
            moved = self.order_drag()
            if not moved:
                break
            offset += moved
        demands = [cards[cell] for cell in sorted(cards)]
        logger.attr('OrderDemands', [f'{order.cn} {have}/{need}' for order, have, need in demands])
        return demands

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

        Returns:
            bool: If the coins of the board went up, False for a button that was fading out with its card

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
        return changed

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
                if self.order_submit_one(buttons[0]):
                    submitted += 1
                continue
            # nothing to submit in this view, look further down
            if scrolls >= 3 or not self.order_scroll():
                break
            scrolls += 1

        logger.attr('OrderSubmitted', submitted)
        return submitted
