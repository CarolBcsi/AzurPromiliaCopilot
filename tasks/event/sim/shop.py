"""
The shops inside a run of 刃鸣！狩猎盛典！: 购物之道 with a tab for each shop, 狩猎凭证 with the vouchers. They take the
money of the run and nothing else, both are open from the outing map and cost no outing point.

What is on sale is read once, SimPolicy.goods_list() decides, then the list is bought.
"""
import re
from dataclasses import dataclass

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.event.sim.asset import SIM_GOODS_BUY, SIM_SHOP_LEAVE
from module.base.button import ClickButton, get_button
from module.ocr.ocr import Ocr, area_offset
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
# A tab has two views at most
SIM_SHOP_VIEWS = 4
# 冒险者工会: the seven hunts by their number, the voucher of the one that was tapped with its price button
SIM_HUNT_XY = {1: (292, 165), 2: (602, 165), 3: (150, 372), 4: (445, 372), 5: (738, 372), 6: (292, 580), 7: (602, 580)}
# From their centers: the picture, a dark ? as long as it is not open, and the ribbon 进行中 below it
SIM_HUNT_PICTURE = (-40, -40, 40, 25)
SIM_HUNT_DONE = (-25, -25, 25, 25)
SIM_HUNT_RIBBON = (-42, 52, 42, 70)
OCR_SIM_HUNT = Ocr((916, 58, 1090, 88), name='OCR_SIM_HUNT')
SIM_HUNT_BUY = ClickButton((960, 642, 1080, 662), name='SIM_HUNT_BUY')
SIM_GUILD_BLANK = ClickButton((750, 170, 770, 190), name='SIM_GUILD_BLANK')
# The sign left of the title leaves too
SIM_GUILD_BACK = ClickButton((46, 30, 64, 48), name='SIM_GUILD_BACK')
SIM_GUILD_CLOSE = ClickButton((1218, 18, 1257, 57), name='SIM_GUILD_CLOSE')
# Label of the hunts on the outing map
HUNT_LABELS = ('悬赏令', '懸賞令')
# Its kind of goods
KIND_VOUCHER = 2
# From the upper left corner of the button of an article to its name, one line or two
SIM_GOODS_NAME = (-38, -104, 150, -62)


@dataclass
class SimGoods:
    """An article that can be bought, as it stands on the screen"""
    ident: int
    button: ClickButton


class SimShop(SimPage):
    """
    Pages:
        guild: 狩猎凭证, a hunt for a deposit. It stands on the map at once and pays by the checks that were passed
        shop: 购物之道
    """
    # Hunts that were tapped in vain today, taps on the one wanted
    sim_hunts_shut: set
    sim_hunt_tries: int
    # A hunt is in progress, the guild says
    sim_hunting: bool

    def sim_hunt_choice(self):
        """
        Returns:
            int | None: The voucher worth its deposit
        """
        goods = {i: g for i, g in self.sim.goods.items()
                 if g['kind'] == KIND_VOUCHER and i not in self.sim_hunts_shut | self.sim_hunts_done}
        return self.policy.goods_choice(self.state, {i: g['cost'] for i, g in goods.items()})

    def sim_hunt_wanted(self):
        """
        Returns:
            bool: If a voucher is worth a visit. One hunt at a time: the last one is over before the next is sold
        """
        if not self.sim.has_money or self.sim_hunted or any(p.label in HUNT_LABELS for p in self.sim_pins):
            return False
        return self.sim_hunt_choice() is not None

    def sim_hunts_over(self):
        """
        Returns:
            set[int]: Hunts with a golden flower, 完了
        """
        return {n for n, xy in SIM_HUNT_XY.items() if self.image_color_count(
            area_offset(SIM_HUNT_DONE, xy), color=(223, 193, 127), threshold=235, count=500)}

    def sim_on_guild(self):
        self.sim_guild_seen = True
        # A tap on X while the pictures come in is lost, and the page does not take another one for long
        if not self.sim_guild_timer.reached():
            return
        if any(self.image_color_count(area_offset(SIM_HUNT_RIBBON, xy), color=(95, 38, 38), threshold=235, count=500)
               for xy in SIM_HUNT_XY.values()):
            # 进行中, the others are not sold until it is over
            self.sim_hunted = self.sim_hunting = True
        over = self.sim_hunts_over()
        dark = {n for n, xy in SIM_HUNT_XY.items() if self.image_crop(area_offset(SIM_HUNT_PICTURE, xy)).std() < 25}
        hunts = {i: goods['order'] for i, goods in self.sim.goods.items() if goods['kind'] == KIND_VOUCHER}
        self.sim_hunts_done |= {i for i, number in hunts.items() if number in over}
        # Not open yet
        self.sim_hunts_shut |= {i for i, number in hunts.items() if number in dark}
        pick = None if self.sim_hunted else self.sim_hunt_choice()
        if pick is None:
            self.sim_hunted = True
            # The voucher that is open covers the close button, which is too pale here for MENU_CLOSE
            opened = re.search(r'\d\D*$', OCR_SIM_HUNT.ocr_single_line(self.device.image))
            if opened:
                self.click_interval(SIM_GUILD_BLANK, interval=2)
            elif self.click_interval(SIM_GUILD_CLOSE if self.sim_guild_close < 2 else SIM_GUILD_BACK, interval=4):
                self.sim_guild_close += 1
            return
        number = self.sim.goods[pick]['order']
        shown = re.search(r'(\d)\D*$', OCR_SIM_HUNT.ocr_single_line(self.device.image))
        if shown and int(shown[1]) == number:
            clicked = self.click_interval(SIM_HUNT_BUY, interval=3)
        else:
            x, y = SIM_HUNT_XY[number]
            clicked = self.click_interval(ClickButton((x - 20, y - 20, x + 20, y + 20), name='SIM_HUNT'), interval=2)
        if clicked:
            logger.attr('SimHunt', number)
            self.sim_hunt_tries += 1
            if self.sim_hunt_tries > 5:
                logger.info(f'Hunt {number} is not open')
                self.sim_hunts_shut.add(pick)
                self.sim_hunt_tries = 0

    def sim_read_goods(self):
        """
        Returns:
            list[SimGoods]: Articles on the screen that are still for sale
        """
        rows = {i: g for i, g in self.sim.goods.items() if not self.state.end or self.state.end in g['starts']}
        out = []
        for button in get_button(SIM_GOODS_BUY).match_multi(self.device.image, search=SIM_GOODS_AREA):
            left, up, right, low = button.area
            if up + SIM_GOODS_NAME[1] < SIM_GOODS_AREA[1]:
                # Cut at the top
                continue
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
            # The first tab is open
            for ident in self.sim_shop_scan(tab if index else None):
                offers.setdefault(ident, index)
        wanted = self.policy.goods_list(self.state, {i: self.sim.price(i) for i in offers})
        logger.attr('SimShopping', [self.sim.goods[i]['name']['cn'] for i in wanted])
        for index, tab in enumerate(tabs):
            if todo := {i for i in wanted if offers[i] == index}:
                self.sim_shop_buy(tab, todo)

    def sim_shop_open(self, tab):
        """
        The tabs answer at once, the articles of the new one fade in. All of them begin at their top.
        """
        self.device.click(tab)
        self.wait_until_stable(ClickButton(SIM_GOODS_AREA, name='SIM_GOODS'), timeout=Timer(1.5, count=3))

    def sim_shop_views(self, until):
        """
        From the top of a tab to its end. Leaves move behind the list, so one drag that changes nothing is its end.

        Args:
            until (callable): Works on the view, True ends it
        """
        for _ in range(SIM_SHOP_VIEWS):
            if until() or not SIM_GOODS_LIST.drag(self):
                return

    def sim_shop_scan(self, tab):
        """
        Args:
            tab (ClickButton | None): None for the one that is open

        Returns:
            list[int]: Articles for sale in a tab
        """
        if tab:
            self.sim_shop_open(tab)
        found = []

        def read():
            found.extend(g.ident for g in self.sim_read_goods() if g.ident not in found)

        self.sim_shop_views(read)
        return found

    def sim_shop_buy(self, tab, todo):
        """
        Args:
            tab (ClickButton):
            todo (set[int]): Articles, all of this tab
        """
        self.sim_shop_open(tab)

        def buy():
            # The list stays as it is, a sold article stays in its place
            for goods in self.sim_read_goods():
                if goods.ident in todo:
                    todo.discard(goods.ident)
                    self.sim_goods_buy(goods)
            return not todo

        self.sim_shop_views(buy)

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
