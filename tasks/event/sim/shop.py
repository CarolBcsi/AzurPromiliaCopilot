"""
The shops inside a run of 刃鸣！狩猎盛典！: 购物之道 with a tab for each shop, 狩猎凭证 with the vouchers. They take the
money of the run and nothing else, both are open from the outing map and cost no outing point.

What is on sale is read once, SimPolicy.goods_list() decides, then the list is bought.
"""
from collections import Counter
from dataclasses import dataclass

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.event.sim.asset import SIM_GOODS_BUY, SIM_SHOP_LEAVE
from module.base.button import ClickButton, get_button
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from tasks.event.sim.page import SimPage

# Icons at the bottom left of the outing map
SIM_SHOP = ClickButton((326, 626, 362, 656), name='SIM_SHOP')
SIM_VOUCHER = ClickButton((226, 626, 262, 656), name='SIM_VOUCHER')
OCR_SIM_SHOP_MONEY = Ocr((1040, 26, 1222, 52), name='OCR_SIM_SHOP_MONEY')
OCR_SIM_SHOP_TABS = Ocr((472, 90, 1228, 116), name='OCR_SIM_SHOP_TABS')
SIM_GOODS_AREA = (470, 130, 1232, 606)
SIM_GOODS_LIST = DragList('SIM_GOODS_LIST', area=SIM_GOODS_AREA, drag_vector=(0.55, 0.65),
                          drag_area=(843, 180, 853, 580))
# From the upper left corner of the button of an article to its name, one line or two
SIM_GOODS_NAME = (-38, -104, 150, -62)


@dataclass
class SimGoods:
    """An article that can be bought, as it stands on the screen"""
    ident: int
    button: ClickButton


class SimShop(SimPage):
    def sim_read_goods(self):
        """
        Returns:
            list[SimGoods]: Articles on the screen that are still for sale
        """
        rows = {i: g for i, g in self.sim.goods.items() if not self.state.end or self.state.end in g['starts']}
        out = []
        for button in get_button(SIM_GOODS_BUY).match_multi(self.device.image, search=SIM_GOODS_AREA):
            left, up, right, low = button.area
            # A sold one has a grey button
            if not self.image_color_count((left + 20, up + 6, right, low - 6), color=(196, 90, 92), threshold=200,
                                          count=100):
                continue
            x1, y1, x2, y2 = SIM_GOODS_NAME
            ocr = Ocr((left + x1, up + y1, left + x2, up + y2), name='OCR_SIM_GOODS')
            text = ''.join(r.ocr_text for r in sorted(ocr.detect_and_ocr(self.device.image), key=lambda r: r.center[1]))
            ident = self.sim.match(text, rows, threshold=0.7)
            if ident is None:
                logger.info(f'An article nobody knows: {text}')
                continue
            out.append(SimGoods(ident, ClickButton((left + 40, up + 8, left + 110, up + 22), name='SIM_GOODS_BUY')))
        return out

    def sim_read_shop_money(self):
        text = ''.join(c for c in OCR_SIM_SHOP_MONEY.ocr_single_line(self.device.image) if c.isdigit())
        return int(text) if text else None

    def sim_shop_tabs(self):
        """
        Returns:
            list[ClickButton]:
        """
        out = []
        for index, row in enumerate(OCR_SIM_SHOP_TABS.detect_and_ocr(self.device.image)):
            x, y = (int(v) for v in row.center)
            out.append(ClickButton((x - 30, y - 6, x + 30, y + 6), name=f'SIM_SHOP_TAB_{index + 1}'))
        return out

    """
    A visit
    """

    def sim_shop_visit(self):
        """
        Reads what every tab sells, then buys what the policy wants.

        Pages:
            in: shop of the run
            out: shop of the run
        """
        logger.hr('Sim shop', level=2)
        self.wait_until_stable(ClickButton(SIM_GOODS_AREA, name='SIM_GOODS'), timeout=Timer(3, count=6))
        self.state.money = self.sim_read_shop_money() or self.state.money
        tabs = self.sim_shop_tabs()
        offers = {}
        for index, tab in enumerate(tabs):
            for ident in self.sim_shop_scan(tab):
                offers.setdefault(ident, index)
        wanted = Counter(self.policy.goods_list(self.state, {i: self.sim.price(i) for i in offers}))
        logger.attr('SimShopping', {self.sim.goods[i]['name']['cn']: n for i, n in wanted.items()})
        for index, tab in enumerate(tabs):
            todo = Counter({i: n for i, n in wanted.items() if offers[i] == index})
            if todo:
                self.sim_shop_buy(tab, todo)

    def sim_shop_open(self, tab):
        """
        The tabs answer at once, the articles of the new one fade in. All of them begin at their top.
        """
        self.device.click(tab)
        self.wait_until_stable(ClickButton(SIM_GOODS_AREA, name='SIM_GOODS'), timeout=Timer(3, count=6))

    def sim_shop_scan(self, tab):
        """
        Returns:
            list[int]: Articles for sale in a tab
        """
        self.sim_shop_open(tab)
        found = []

        def read():
            found.extend(g.ident for g in self.sim_read_goods() if g.ident not in found)

        SIM_GOODS_LIST.insight(self, find=read)
        return found

    def sim_shop_buy(self, tab, todo):
        """
        Args:
            tab (ClickButton):
            todo (Counter): Article -> how many, all of this tab
        """
        self.sim_shop_open(tab)
        SIM_GOODS_LIST.drag_to_start(self)

        def buy():
            while rows := [g for g in self.sim_read_goods() if todo[g.ident] > 0]:
                todo[rows[0].ident] -= 1
                if not self.sim_goods_buy(rows[0]):
                    return True
            return None if +todo else True

        SIM_GOODS_LIST.insight(self, find=buy)

    def sim_goods_buy(self, goods):
        """
        Returns:
            bool: If the money went down
        """
        name = self.sim.goods[goods.ident]['name']['cn']
        before = self.sim_read_shop_money()
        for _ in self.loop(timeout=12):
            money = self.sim_read_shop_money()
            if money is not None and before is not None and money < before:
                logger.info(f'Bought {name} for {before - money}')
                self.state.money = money
                return True
            if self.appear(SIM_SHOP_LEAVE):
                self.click_interval(goods.button, interval=5)
        logger.warning(f'{name} was not bought')
        return False
