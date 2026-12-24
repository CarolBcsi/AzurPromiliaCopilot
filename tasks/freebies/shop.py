import re
from collections import Counter

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.freebies.asset import (
    SHOP_CHECK, SHOP_DAY_CLAIM, SHOP_DIALOG_CLOSE, SHOP_FREE_CLAIM, SHOP_GOTO_FEATURED, SHOP_GOTO_GIFT,
    SHOP_TAB_FEATURED_ON, SHOP_TAB_GIFT_ON)
from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_shop
from tasks.base.ui import UI
from tasks.shop.mall import LabelSwitch, label_luma

# Bottom tabs that hold the packs: I 新星优荐 (monthly card, paid packs) and II 甄选星品 (初见赠礼, 启程补给,
# 限时珍藏, 日常珍供). The others are cosmetics, the real-money top-up and currency exchanges.
# BlueStacks / softer renderers degrade 13-15px template matching on these labels,
# so match via OCR + active gold pill luma.
SHOP_TAB_FEATURED_BOX = (120, 668, 260, 696)
SHOP_TAB_BUTTONS = {'新星优荐': SHOP_GOTO_FEATURED, '甄选星品': SHOP_GOTO_GIFT}


class ShopTabSwitch(LabelSwitch):
    def __init__(self):
        super().__init__(
            'ShopTab',
            area=(0, 660, 1280, 699),
            labels=tuple(SHOP_TAB_BUTTONS),
            aliases={'新星优荐': ('おすすめ', 'おススメ'), '甄选星品': ('厳選星品',)},
            dark=True,
            drag=DragList('SHOP_TAB_BAR', area=(150, 660, 1130, 699), direction='right'),
        )

    def get(self, main):
        state = super().get(main)
        if state != 'unknown':
            return state
        # A scrolled bar can put the selected 甄选星品 over the usual 新星优荐 slot.
        labels = self.read(main)
        if '甄选星品' in labels and labels['甄选星品'][0][0] >= SHOP_TAB_FEATURED_BOX[2]:
            p5, p50, p95 = label_luma(main.device.image, SHOP_TAB_FEATURED_BOX)
            if p50 >= 130 and p50 > (p5 + p95) / 2:
                return '新星优荐'
        if main.appear(SHOP_TAB_FEATURED_ON):
            return '新星优荐'
        if main.appear(SHOP_TAB_GIFT_ON):
            return '甄选星品'
        return 'unknown'

    def click(self, state, main):
        if super().click(state, main):
            return True
        btn = SHOP_TAB_BUTTONS.get(state)
        if btn is not None and main.appear(btn):
            main.device.click(btn)
            return True
        return False

    def handle_swipe(self, state, main):
        if self.drag is None or state in self.read(main):
            return False
        if main.appear(SHOP_TAB_BUTTONS[state]):
            return False
        # Scroll back even when the second tab is still visible but the first is off screen.
        self.drag.drag(main, forward=False)
        return True


SHOP_TAB = ShopTabSwitch()
# Sub tabs along the top bar, e.g. 初见赠礼, 启程补给, 限时珍藏, 日常珍供. Sub tabs come and go
# (初见赠礼 is gone once its last day is claimed) and the bar shifts a little when the last one
# is selected, so the labels are read instead of using fixed slots.
# The NEW tags above the labels are at y ~86, the labels at y ~96.
OCR_SHOP_SUB_TABS = Ocr((430, 80, 1240, 116), name='OCR_SHOP_SUB_TABS')
SHOP_GRID = ClickButton((430, 140, 1220, 630), name='SHOP_GRID')
# The only texts a free pack is ever opened and confirmed with (CN, JP), a price (¥68.00, 300) never reads like this
FREE_CLAIM_TEXTS = ('免费领取', '無料受け取り')
FREE_CLAIM_TEXT = FREE_CLAIM_TEXTS[0]
# The confirm button of a pack dialog, under the item list or the quantity selector
OCR_SHOP_DIALOG_CONFIRM = Ocr((700, 460, 970, 490), name='OCR_SHOP_DIALOG_CONFIRM')
SHOP_DIALOG_CONFIRM = ClickButton((690, 458, 980, 492), name='SHOP_DIALOG_CONFIRM')
# Claims confirmed for one pack that stays free, then it is left alone
SHOP_PACK_TRIES = 3


class ShopReward(UI):
    def shop_sub_tabs(self):
        """
        Returns:
            list[tuple[str, ClickButton]]: First 3 characters of the label and button of the sub tabs
                on screen, from left to right. Labels cut by the end of the bar are read partly.
        """
        tabs = []
        for result in OCR_SHOP_SUB_TABS.detect_and_ocr(self.device.image):
            x, y = result.center
            if y < 92 or not re.search(r'[\u4e00-\u9fff\u3040-\u30ff]{2}', result.ocr_text):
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

    def shop_free_packs(self):
        """
        Returns:
            list[ClickButton]: Buttons of the cards that read exactly 免费领取
        """
        buttons = []
        for button in self.match_multi(SHOP_FREE_CLAIM, search=None):
            x1, y1, x2, y2 = button.area
            text = Ocr((x1 - 20, y1 - 5, x2 + 20, y2 + 5), name='OCR_SHOP_CARD').ocr_single_line(self.device.image)
            if text in FREE_CLAIM_TEXTS:
                buttons.append(ClickButton((x1 - 30, y1 - 5, x2 + 30, y2 + 5), name='SHOP_FREE_PACK'))
        return buttons

    def shop_pack_name(self, pack):
        """
        Args:
            pack (ClickButton): From shop_free_packs()

        Returns:
            str: Title of the card, at its right edge above the button. '' if nothing was read
        """
        x1, y1, x2, _ = pack.area
        x = (x1 + x2) // 2
        return Ocr((x - 130, y1 - 90, x + 72, y1 - 59), name='OCR_SHOP_PACK_NAME').ocr_single_line(self.device.image)

    def handle_shop_dialog(self):
        """
        The dialog of a pack, opened by the button of its card. Confirm only if the confirm button
        reads exactly 免费领取, the quantity stays at what the dialog opens with. Anything else is closed.

        Returns:
            str | None: 'claim' if the free claim was confirmed, 'close' if another dialog was closed, None if nothing
                was clicked
        """
        if not self.appear(SHOP_DIALOG_CLOSE):
            # A dialog fades in, its button may not read 免费领取 at first: not closed in the 3 s after it is seen
            self.interval_reset(SHOP_DIALOG_CLOSE, interval=3)
            return None
        text = OCR_SHOP_DIALOG_CONFIRM.ocr_single_line(self.device.image)
        timer = self.get_interval_timer(SHOP_DIALOG_CONFIRM, interval=6)
        if text in FREE_CLAIM_TEXTS:
            if timer.reached():
                logger.info('Shop dialog confirm 免费领取')
                self.device.click(SHOP_DIALOG_CONFIRM)
                timer.reset()
                return 'claim'
            return None
        if not timer.reached():
            # Just confirmed: the button shows a press ripple over its text until the dialog closes
            return None
        if self.appear_then_click(SHOP_DIALOG_CLOSE, interval=3):
            logger.warning(f'Shop dialog is not a free claim ({text!r}), closed')
            return 'close'
        return None

    def shop_claim_free(self):
        """
        Claim what is free on the opened sub tab until none is left:
        - 免费领取 of a free pack: open its dialog, confirm its 免费领取
        - 可领取 of the day cards of a pack bought already, claimed straight away
        Prices are never clicked. A dialog that does not confirm with 免费领取 is closed and its pack left alone, and so
        is a pack that stays free after SHOP_PACK_TRIES claims: they would be opened again without end.

        Returns:
            int: Claims clicked

        Pages:
            in: page_shop
            out: page_shop
        """
        claimed = 0
        # Title of the pack opened last, claims confirmed per title
        opened = None
        tries = Counter()
        confirm = Timer(1.5, count=3)
        for _ in self.loop():
            if self.handle_reward():
                confirm.clear()
                continue
            handled = self.handle_shop_dialog()
            if handled:
                if handled == 'claim':
                    claimed += 1
                    tries[opened] += 1
                elif not tries[opened]:
                    tries[opened] = SHOP_PACK_TRIES
                confirm.clear()
                continue
            if self.appear(SHOP_DIALOG_CLOSE):
                # Waiting for the claim to go through
                confirm.clear()
                continue
            if not self.appear(SHOP_CHECK):
                confirm.clear()
                continue
            packs = {self.shop_pack_name(pack): pack for pack in self.shop_free_packs()}
            name = next((name for name in packs if tries[name] < SHOP_PACK_TRIES), None)
            if name is not None:
                confirm.clear()
                if self.get_interval_timer(packs[name], interval=3).reached():
                    logger.info(f'Shop open free pack {name!r}')
                    self.device.click(packs[name])
                    self.interval_reset(packs[name], interval=3)
                    opened = name
                continue
            if self.appear_then_click(SHOP_DAY_CLAIM, interval=3):
                logger.info('Shop claim day reward')
                claimed += 1
                confirm.clear()
                continue
            if not confirm.started():
                confirm.start()
            if confirm.reached():
                for name in packs:
                    logger.warning(f'Shop free pack {name!r} cannot be claimed, skipped in this run')
                break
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
        # Wait for the curtain wipe that opens the shop, the bottom tabs show after it
        for _ in self.loop(timeout=Timer(10)):
            if SHOP_TAB.appear(main=self) or self.appear(SHOP_GOTO_FEATURED) or self.appear(SHOP_GOTO_GIFT):
                break
        claimed = 0
        for tab in SHOP_TAB_BUTTONS:
            logger.info(f'ShopTab set to {tab}')
            attempts = 0
            retry = Timer(2)
            for _ in self.loop(timeout=Timer(25)):
                if not self.appear(SHOP_CHECK):
                    continue
                current = SHOP_TAB.get(self)
                logger.attr('ShopTab', current)
                if current == tab:
                    claimed += self.shop_claim_tab()
                    break
                if attempts >= 3 or not retry.reached():
                    continue
                if SHOP_TAB.click(tab, self) or SHOP_TAB.handle_swipe(tab, self):
                    attempts += 1
                    retry.reset()
            else:
                logger.warning(f'Shop tab {tab} did not open in time, skipping its packs')
        logger.attr('ShopClaimed', claimed)
        return claimed
