import re

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import (
    SHOP_CHECK, SHOP_DAY_CLAIM, SHOP_FREE_CLAIM, SHOP_GOTO_FEATURED, SHOP_GOTO_GIFT, SHOP_TAB_FEATURED_ON,
    SHOP_TAB_GIFT_ON)
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.base.page import page_shop
from tasks.base.ui import UI

# Bottom tabs that hold the packs, (selected, click to select):
# I 新星优荐 (monthly card, paid packs) and II 甄选星品 (初见赠礼, 启程补给, 限时珍藏, 日常珍供).
# The others are cosmetics, the real-money top-up and currency exchanges.
SHOP_TABS = (
    (SHOP_TAB_FEATURED_ON, SHOP_GOTO_FEATURED),
    (SHOP_TAB_GIFT_ON, SHOP_GOTO_GIFT),
)
# Sub tabs along the top bar, e.g. 初见赠礼, 启程补给, 限时珍藏, 日常珍供. Sub tabs come and go
# (初见赠礼 is gone once its last day is claimed) and the bar shifts a little when the last one
# is selected, so the labels are read instead of using fixed slots.
# The NEW tags above the labels are at y ~86, the labels at y ~96.
OCR_SHOP_SUB_TABS = Ocr((430, 80, 1240, 116), name='OCR_SHOP_SUB_TABS')
SHOP_GRID = ClickButton((430, 140, 1220, 630), name='SHOP_GRID')


class ShopReward(UI):
    def shop_tab_set(self, check, click):
        """
        Pages:
            in: page_shop
            out: page_shop, the bottom tab selected
        """
        for _ in self.loop(timeout=15):
            if self.appear(check):
                return True
            if self.appear_then_click(click, interval=3):
                continue
        logger.warning(f'Shop tab {check} not selected')
        return False

    def shop_sub_tabs(self):
        """
        Returns:
            list[tuple[str, ClickButton]]: First 3 characters of the label and button of the sub tabs
                on screen, from left to right. Labels cut by the end of the bar are read partly.
        """
        tabs = []
        for result in OCR_SHOP_SUB_TABS.detect_and_ocr(self.device.image):
            x, y = result.center
            if y < 92 or not re.search(r'[\u4e00-\u9fff]{2}', result.ocr_text):
                continue
            tabs.append((x, result.ocr_text[:3], ClickButton((x - 50, 84, x + 50, 112), name='SHOP_SUB_TAB')))
        tabs.sort(key=lambda tab: tab[0])
        return [(name, button) for _, name, button in tabs]

    def shop_sub_tab_open(self, button):
        """
        Pages:
            in: page_shop
            out: page_shop, the sub tab opened and its packs loaded
        """
        self.device.click(button)
        settle = Timer(1.5, count=3).start()
        for _ in self.loop():
            if self.handle_reward():
                settle.reset()
                continue
            if settle.reached() and self.appear(SHOP_CHECK):
                break
        self.wait_until_stable(SHOP_GRID, timeout=Timer(3, count=6))

    def shop_claim_tab(self):
        """
        Visit every sub tab of the selected bottom tab.

        Returns:
            int: Claims clicked

        Pages:
            in: page_shop
            out: page_shop
        """
        claimed = 0
        visited = set()
        for _ in range(10):
            tabs = [tab for tab in self.shop_sub_tabs() if tab[0] not in visited]
            if not tabs:
                break
            name, button = tabs[0]
            logger.info(f'Shop sub tab: {name}')
            visited.add(name)
            self.shop_sub_tab_open(button)
            claimed += self.shop_claim_free()
        return claimed

    def shop_claim_free(self):
        """
        Click 可领取 of the day cards of a pack bought already until none is left,
        the reward of the day is claimed straight away. Prices are never clicked.

        Packs priced 免费领取 are only logged: their button opens the purchase dialog of the shop
        (购买后获得以下道具 / quantity selector, confirmed by another 免费领取), and purchase
        dialogs are never confirmed.

        Returns:
            int: Claims clicked

        Pages:
            in: page_shop
            out: page_shop
        """
        claimed = 0
        confirm = Timer(1.5, count=3)
        for _ in self.loop():
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.appear(SHOP_CHECK):
                confirm.clear()
                continue
            if self.appear_then_click(SHOP_DAY_CLAIM, interval=3):
                logger.info('Shop claim day reward')
                claimed += 1
                confirm.clear()
                continue
            if not confirm.started():
                confirm.start()
            if confirm.reached():
                break
        if self.appear(SHOP_FREE_CLAIM):
            logger.info('Shop has a 免费领取 pack, left alone: it opens the purchase dialog')
        return claimed

    def shop_claim_all(self):
        """
        Look through the sub tabs of the pack tabs and claim what is free.

        Returns:
            int: Claims clicked

        Pages:
            in: Any
            out: page_shop
        """
        logger.hr('Shop free packs', level=2)
        self.ui_ensure(page_shop)
        # Wait for the curtain wipe that opens the shop
        for _ in self.loop(timeout=10):
            if any(self.appear(button) for tab in SHOP_TABS for button in tab):
                break
        claimed = 0
        for check, click in SHOP_TABS:
            if not self.shop_tab_set(check, click):
                continue
            claimed += self.shop_claim_tab()
        logger.attr('ShopClaimed', claimed)
        return claimed
