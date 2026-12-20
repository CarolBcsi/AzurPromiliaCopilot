"""Sell the guide's boosted finished goods through 货品出售."""
import re
import unicodedata
from dataclasses import dataclass
from functools import cache

from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import POPUP_CONFIRM
from assets.home.hub.asset import HOME_GOTO_SALE
from module.base.button import ClickButton
from module.base.lang import game_lang
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_home
from tasks.home.base import HomeUI
from tasks.home.cook import GUIDE_GOLD_DISHES
from tasks.home.keywords import HomeCooking, HomeProduct, HomeSellPrice

OCR_SALE_STOCK = Ocr((40, 105, 748, 674), name='OCR_HOME_SALE_STOCK')
OCR_SALE_PREVIEW = Ocr((690, 65, 1280, 237), name='OCR_HOME_SALE_PREVIEW')
OCR_SALE_FOOTER = Ocr((780, 526, 1280, 720), name='OCR_HOME_SALE_FOOTER')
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


def sale_label(rows, label):
    return next((row for row in rows if normalize(row.ocr_text) == label), None)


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


def sale_preview(rows, title):
    for row in rows:
        if row.box[0] < title.box[0] - 10 or '预计收入' not in sale_text(row.ocr_text):
            continue
        text = sale_text(row.ocr_text).replace('预计收入', '')
        if text.isdecimal():
            return int(text)
        x1, y1, x2, y2 = row.box
        numbers = [sale_text(r.ocr_text) for r in rows if x1 - 90 <= r.box[0] <= x2 + 15
                   and y1 - 70 <= r.box[1] <= y2 + 8 and sale_text(r.ocr_text).isdecimal()]
        if len(numbers) == 1:
            return int(numbers[0])
        if not numbers and sale_label(rows, '在左侧选择需要售出的商品') is not None:
            return 0
    return None


def sale_offers(rows, bag, title, remaining):
    """Read a card only when its exact name, quantity and marked-up unit price agree."""
    prices = guide_sale_prices()
    width = (title.box[0] - bag.box[0]) / 2
    offers = []
    for row in rows:
        x1, y1, x2, y2 = row.box
        if not bag.box[0] - 22 <= x1 < title.box[0] - 40 or y1 <= bag.box[3] or y2 > 630:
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
    def sale_rows(self):
        image = self.device.image
        return (OCR_SALE_STOCK.detect_and_ocr(image) + OCR_SALE_PREVIEW.detect_and_ocr(image)
                + OCR_SALE_FOOTER.detect_and_ocr(image))

    def sale_open(self):
        self.ui_ensure(page_home)
        if not self.appear_then_click(HOME_GOTO_SALE, interval=2):
            logger.warning('货品出售 entry not found in the home hub')
            return False
        for _ in self.loop(timeout=6):
            rows = self.sale_rows()
            if sale_label(rows, '我的背包') is not None and sale_label(rows, '货品出售') is not None:
                return True
        logger.warning('货品出售 did not open')
        return False

    def sale_max_mode(self, rows):
        option = sale_label(rows, '最大模式')
        if option is None:
            return False
        x1, y1, _, y2 = option.box
        tick = self.device.image[y1 - 8:y2 + 6, max(0, x1 - 33):x1 + 22].astype(int)
        r, g, b = tick[..., 0], tick[..., 1], tick[..., 2]
        return ((g > r + 20) & (g > b + 12)).sum() >= 5

    def sale_one(self, offer, used):
        logger.info(f'Guide sale: {offer.count} x {offer.name} at {offer.unit_price}')
        if not self.click_interval(offer.button, interval=2):
            return False
        for _ in self.loop(timeout=5):
            rows = self.sale_rows()
            title = sale_label(rows, '货品出售')
            if title is None or sale_week(rows) != used or sale_preview(rows, title) != offer.proceeds:
                continue
            confirm = sale_label(rows, '出售')
            if confirm is None or confirm.box[0] <= title.box[0] or confirm.box[1] < 400:
                continue
            if self.click_interval(ClickButton(confirm.box, name='HOME_SALE_CONFIRM'), interval=2):
                break
        else:
            logger.warning(f'Guide sale preview was not verified for {offer.name}')
            return False
        for _ in self.loop(timeout=6):
            if self.appear(POPUP_CONFIRM):
                logger.warning(f'Unexpected confirmation during guide sale of {offer.name}')
                self.handle_popup_cancel()
                return False
            if sale_week(self.sale_rows()) == used + offer.proceeds:
                return True
        logger.warning(f'Guide sale receipt unconfirmed: {offer.name}, {offer.count}, expected {offer.proceeds}')
        return False

    def sell_guide_goods(self):
        if game_lang() != 'cn' or not self.sale_open():
            return 0
        sold = 0
        total = 0
        sorted_by_boost = False
        for _ in range(GUIDE_SALE_VIEWS + GUIDE_SALE_STACKS):
            rows = self.sale_rows()
            title = sale_label(rows, '货品出售')
            bag = sale_label(rows, '我的背包')
            used = sale_week(rows)
            if title is None or bag is None or used is None or used >= WEEKLY_SALE_CAP:
                break
            if sale_preview(rows, title) != 0 or not self.sale_max_mode(rows):
                logger.info('Guide sale needs an empty cart in 最大模式')
                break
            if not sorted_by_boost:
                sort = sale_label(rows, '按涨幅进行排序')
                if sort is not None:
                    y = (sort.box[1] + sort.box[3]) / 2
                    options = [r for r in rows if sort.box[2] <= r.box[0] < title.box[0]
                               and r.box[1] - 5 <= y <= r.box[3] + 5]
                    enabled = sale_label(options, '开启')
                    if enabled is not None and self.click_interval(
                            ClickButton(enabled.box, name='HOME_SALE_SORT'), interval=2):
                        self.wait_until_stable(ClickButton((bag.box[0], 165, title.box[0], 585),
                                                           name='HOME_SALE_STOCK'))
                        sorted_by_boost = True
                        continue
                sorted_by_boost = True
            offers = sale_offers(rows, bag, title, WEEKLY_SALE_CAP - used)
            if offers:
                if not self.sale_one(offers[0], used):
                    break
                sold += 1
                total += offers[0].proceeds
                if sold >= GUIDE_SALE_STACKS:
                    break
                self.device.screenshot()
                continue
            x = (bag.box[0] + title.box[0]) // 2
            self.device.drag((x, 520), (x, 300), name='HOME_SALE_DRAG')
            self.wait_until_stable(ClickButton((bag.box[0], 165, title.box[0], 585), name='HOME_SALE_STOCK'))
        for _ in self.loop(skip_first=False, timeout=5):
            if self.ui_page_appear(page_home):
                break
            self.appear_then_click(MENU_CLOSE, interval=2)
        logger.attr('GuideSale', f'{sold} stacks, {total} coins verified')
        return total
