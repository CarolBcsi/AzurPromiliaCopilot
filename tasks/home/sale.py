"""Sell the guide's boosted finished goods through 货品出售."""
import re
import unicodedata
from dataclasses import dataclass
from functools import cache

from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import POPUP_CONFIRM
from assets.home.hub.asset import HOME_GOTO_SALE
from assets.home.sale.asset import (
    HOME_SALE_BAG, HOME_SALE_CONFIRM, HOME_SALE_EMPTY, HOME_SALE_MAX, HOME_SALE_SORT_ENABLE, HOME_SALE_TITLE,
)
from module.base.button import ClickButton
from module.base.lang import game_lang
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_home
from tasks.home.base import HomeUI
from tasks.home.cook import GUIDE_GOLD_DISHES
from tasks.home.keywords import HomeCooking, HomeProduct, HomeSellPrice

SALE_STOCK = ClickButton((418, 162, 900, 590), name='HOME_SALE_STOCK')
OCR_SALE_STOCK = Ocr(SALE_STOCK.area, name='OCR_HOME_SALE_STOCK')
OCR_SALE_PREVIEW = Ocr((1035, 114, 1198, 162), name='OCR_HOME_SALE_PREVIEW')
OCR_SALE_FOOTER = Ocr((978, 681, 1278, 720), name='OCR_HOME_SALE_FOOTER')
WEEKLY_SALE_CAP = 10_000_000
GUIDE_SALE_VIEWS = 8
GUIDE_SALE_STACKS = 4
REGEX_WEEK = re.compile(r'本周获取上限[:：]?(\d+)/(\d+)')
REGEX_QUANTITY = re.compile(r'数量[:：]?(\d+)')


def sale_text(text):
    return re.sub(r'[\s,，]', '', unicodedata.normalize('NFKC', text))


@cache
def guide_sale_prices():
    dishes = {('common_item', item) for ident in GUIDE_GOLD_DISHES
              for _, _, item in HomeCooking.find(ident).variants}
    boards = {HomeProduct.find(ident).output[:2] for ident in (302001, 302002)}
    crafts = {r.output[:2] for r in HomeProduct.all() if r.tab == '1008' and r.output[0] == 'common_item'} - boards
    return {normalize(price.cn): price for price in HomeSellPrice.all()
            if price.item in dishes or price.item in crafts}


def sale_boosted_price(price):
    return (135 * price + 99) // 100


@dataclass(frozen=True)
class SaleOffer:
    name: str
    count: int
    unit_price: int
    button: ClickButton

    @property
    def proceeds(self):
        return self.count * self.unit_price


def sale_week(rows):
    for row in rows:
        if '本周获取上限' not in sale_text(row.ocr_text):
            continue
        y = (row.box[1] + row.box[3]) / 2
        line = sorted((r for r in rows if r.box[0] >= row.box[0] and r.box[1] - 4 <= y <= r.box[3] + 4),
                      key=lambda r: r.box[0])
        match = REGEX_WEEK.search(sale_text(''.join(r.ocr_text for r in line)))
        if match is not None and int(match[2]) == WEEKLY_SALE_CAP and int(match[1]) <= WEEKLY_SALE_CAP:
            return int(match[1])
    return None


def sale_offers(rows, remaining):
    """Read a card only when its exact name, quantity and marked-up unit price agree."""
    prices = guide_sale_prices()
    left, top, right, bottom = SALE_STOCK.area
    width = (right - left) / 2
    offers = []
    for row in rows:
        x1, y1, x2, y2 = row.box
        if not left <= x1 < right or y1 < top or y2 > bottom:
            continue
        name, _, quantity = sale_text(row.ocr_text).partition('数量')
        price = prices.get(normalize(name))
        if price is None or price.price <= 0:
            continue
        height = max(y2 - y1, 12)
        if not quantity:
            counts = [match[1] for cell in rows if x2 <= cell.box[0] < x1 + width
                      and abs(cell.box[1] - y1) <= height
                      and (match := REGEX_QUANTITY.fullmatch(sale_text(cell.ocr_text)))]
            if len(counts) != 1:
                continue
            quantity = counts[0]
        quantity = quantity.lstrip(':')
        if not quantity.isdecimal() or len(quantity) > 6:
            continue
        count = int(quantity)
        unit_price = sale_boosted_price(price.price)
        if not 0 < count * unit_price <= remaining:
            continue
        if any(str(unit_price) == sale_text(cell.ocr_text) for cell in rows
               if x1 - 14 <= cell.box[0] < x1 + width / 2 and y2 < cell.box[1] <= y2 + 4 * height):
            offers.append(SaleOffer(price.cn, count, unit_price, ClickButton(row.box, name='HOME_SALE_ITEM')))
    return sorted(offers, key=lambda offer: -offer.proceeds)


class HomeSale(HomeUI):
    def sale_appear(self):
        return self.appear(HOME_SALE_TITLE) and self.appear(HOME_SALE_BAG)

    def sale_week(self):
        return sale_week(OCR_SALE_FOOTER.detect_and_ocr(self.device.image))

    def sale_preview(self):
        if self.appear(HOME_SALE_EMPTY):
            return 0
        text = sale_text(OCR_SALE_PREVIEW.ocr_single_line(self.device.image))
        return int(text) if text.isdecimal() else None

    def sale_open(self):
        self.ui_ensure(page_home)
        if not self.appear_then_click(HOME_GOTO_SALE, interval=2):
            logger.warning('货品出售 entry not found in the home hub')
            return False
        for _ in self.loop(timeout=6):
            if self.sale_appear():
                return True
        logger.warning('货品出售 did not open')
        return False

    def sale_max_mode(self):
        if not self.appear(HOME_SALE_MAX):
            return False
        tick = self.image_crop(HOME_SALE_MAX, copy=False).astype(int)
        r, g, b = tick[..., 0], tick[..., 1], tick[..., 2]
        return ((g > r + 20) & (g > b + 12)).sum() >= 5

    def sale_one(self, offer, used):
        logger.info(f'Guide sale: {offer.count} x {offer.name} at {offer.unit_price}')
        for _ in self.loop(skip_first=False, timeout=3):
            if not self.sale_appear():
                return False
            if self.click_interval(offer.button, interval=2):
                break
        else:
            return False
        for _ in self.loop(timeout=5):
            if not self.sale_appear() or self.sale_week() != used or self.sale_preview() != offer.proceeds:
                continue
            if self.appear_then_click(HOME_SALE_CONFIRM, interval=2):
                break
        else:
            logger.warning(f'Guide sale preview was not verified for {offer.name}')
            return False
        for _ in self.loop(timeout=6):
            if self.appear(POPUP_CONFIRM):
                logger.warning(f'Unexpected confirmation during guide sale of {offer.name}')
                self.handle_popup_cancel()
                return False
            if self.sale_appear() and self.sale_week() == used + offer.proceeds:
                return True
        logger.warning(f'Guide sale receipt unconfirmed: {offer.name}, {offer.count}, expected {offer.proceeds}')
        return False

    def sell_guide_goods(self):
        if game_lang() != 'cn' or not self.sale_open():
            return 0
        sold = 0
        total = 0
        sort_attempted = False
        view = 1
        for _ in range(GUIDE_SALE_VIEWS + GUIDE_SALE_STACKS):
            if not self.sale_appear():
                break
            used = self.sale_week()
            if used is None or used >= WEEKLY_SALE_CAP:
                break
            if self.sale_preview() != 0 or not self.sale_max_mode():
                logger.info('Guide sale needs an empty cart in 最大模式')
                break
            if not sort_attempted:
                sort_attempted = True
                if self.appear_then_click(HOME_SALE_SORT_ENABLE, interval=2):
                    self.wait_until_stable(SALE_STOCK)
                    continue
            rows = OCR_SALE_STOCK.detect_and_ocr(self.device.image)
            offers = sale_offers(rows, WEEKLY_SALE_CAP - used)
            if offers:
                if not self.sale_one(offers[0], used):
                    break
                sold += 1
                total += offers[0].proceeds
                if sold >= GUIDE_SALE_STACKS:
                    break
                self.device.screenshot()
                continue
            # The first inventory view is already visible. Sale slots are not extra scrolls.
            if view >= GUIDE_SALE_VIEWS:
                break
            self.device.drag((687, 520), (687, 300), name='HOME_SALE_DRAG')
            self.wait_until_stable(SALE_STOCK)
            view += 1
        for _ in self.loop(skip_first=False, timeout=5):
            if self.ui_page_appear(page_home):
                break
            self.appear_then_click(MENU_CLOSE, interval=2)
        logger.attr('GuideSale', f'{sold} stacks, {total} coins verified')
        return total
