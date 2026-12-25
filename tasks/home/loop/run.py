"""
家园循环模式 at work (HomeLoop.Mode run). The plan is the one of the dry run, the hands are those of the chores: the
same lists, cards and drags as the other modes, nothing here reads a picture of its own.

So far the production buildings (HomeProduce) and the sale (Home) go by it, and no order is left out as too much work.
Cooking, milling, farming and feeding stay with the mode the player has on.
"""
import time

from alasio.logger import logger

from tasks.home.base import home_coin_guide, home_loop_leads
from tasks.home.keywords import HomeBuilding, HomeProduct
from tasks.home.loop.catalog import base_key
from tasks.home.loop.day import item_name
from tasks.home.loop.notes import STATION_TASKS, HomeLoopNotes
from tasks.home.loop.plan import raw_goods
from tasks.home.loop.state import key_of
from tasks.home.produce import material_keys
from tasks.home.sale import guide_dishes, sale_goods


# A stack an open order wants some of goes only if it is worth this many of the order
ORDERS_WORTH = 4


class HomeLoopRun(HomeLoopNotes):
    # Raw goods HomeProduce keeps (MaterialReserve) and what the orders, the forge and the cards take, of this visit
    loop_reserves = {}

    def loop_leads(self):
        """
        Returns:
            bool: If the loop does the work of this visit itself
        """
        return self.loop_state is not None and home_loop_leads(self.config)

    def loop_begin(self):
        super().loop_begin()
        self.loop_reserves = {}

    def loop_kept(self):
        kept = super().loop_kept()
        for key, amount in self.loop_reserves.items():
            kept[key] = kept.get(key, 0) + amount
        return kept

    def loop_work(self):
        """
        Returns:
            LoopDay | None: What to do on this visit, None if the plan failed: the chores go on without it
        """
        try:
            self.loop_records()
            return self.loop_today()
        except Exception as e:
            logger.exception(e)
            logger.error('Bug: the plan of the home loop failed, it starts and sells nothing on this visit')
            return None

    """
    Production
    """

    def produce_rest(self, reserves, reserve):
        finish = super().produce_rest(reserves, reserve)
        if not self.loop_leads():
            return finish
        self.loop_reserves = dict.fromkeys(raw_goods(), reserve)
        for ref, amount in reserves.items():
            self.loop_reserves[key_of(ref)] = self.loop_reserves.get(key_of(ref), 0) + amount
        day = self.loop_work()
        if day is None:
            return finish
        batches = {}
        for key, amount in day.start:
            recipe = day.catalog.recipes[key]
            # the kitchen and the mill have tasks of their own, 木炭 of another wood is not told apart by the hands
            if recipe.building not in STATION_TASKS and '#' not in key:
                batches.setdefault(recipe.building, []).append((HomeProduct.find(recipe.product), amount))
        if not batches:
            return finish
        logger.hr('Loop production', level=1)
        self.building_list_open()
        slots = self.building_layout().slots_of
        for ident in sorted(batches, key=lambda b: (slots(b) or [99])[0]):
            building = HomeBuilding.find(ident)
            tile = self.building_goto(building) or self.building_find(building)
            if tile is None:
                logger.warning(f'{building.cn} is not in the building list')
                continue
            finish += self.loop_timed(f'station:{ident}',
                                      lambda b=building, t=tile, n=batches[ident]: self.loop_fill(b, t, n))
        return finish

    def loop_fill(self, building, tile, batches):
        """
        Fill the free rows of a building.

        Args:
            building (HomeBuilding):
            tile (ClickButton): Of it, in view
            batches (list[tuple[HomeProduct, int]]): The most wanted first

        Returns:
            list[int]: Seconds until each working row is done

        Pages:
            in: page_home_building
            out: page_home_building
        """
        from tasks.base.page import page_home_building
        kept = {_ref(key): amount for key, amount in self.loop_kept().items()}
        self.loop_station = building.id
        try:
            self.produce_open_tile(building, tile)
            # the queue as it is now goes into the record before anything is added to it
            finish = self.panel_finish_times()
            started = 0
            for recipe, amount in batches:
                if not self.panel_idle_rows():
                    break
                made, _, goods = self.produce_recipe(building, recipe, None, 0, reserves=kept, guide=True,
                                                     amount=amount)
                if made is None:
                    # not confirmed: no second tap on a start that may have gone through
                    break
                started += made
                if made:
                    logger.attr('LoopBatch', f'{made} {recipe.cn}: ' + ', '.join(
                        f'{item_name(key_of(ref))} {owned} - {need * made}, keeps {kept.get(ref, 0)}'
                        for ref, (owned, need) in zip(material_keys(recipe, goods), goods)))
            self.produce_made += started
            if started:
                self.device.screenshot()
                finish = self.panel_finish_times()
        finally:
            self.loop_station = 0
        self.ui_goto(page_home_building)
        return finish

    """
    Sale
    """

    def loop_sale_goods(self):
        """
        Returns:
            dict[str, tuple[HomeSellPrice, bool]]: See tasks/home/sale.py sale_goods(): the handicrafts the day plan
                lets go, at the base price too if they will not see their day before the week ends or lie there for
                more than a week. The food is cooked by the mode the player has on: only the gold dishes of the guide
        """
        day = self.loop_work()
        if day is None:
            return {}
        now, wanted = time.time(), self.loop_state.board_needs()
        out, shown = {}, {}
        for name, (price, _) in sale_goods(guide=True).items():
            if price.item in guide_dishes():
                if home_coin_guide(self.config):
                    out[name] = price, False
                    shown[price.cn] = 'marked up'
                continue
            key = base_key(key_of(price.item))
            rule = day.sales.get(key)
            # a stack goes as a whole, with what the orders on the board want of it
            if rule is not None and rule.marked_up >= ORDERS_WORTH * wanted.get(key, 0):
                # at the base price only if most of it may go
                usual = rule.usual * 2 > rule.marked_up
                out[name] = price, usual
                shown[price.cn] = f'{self.loop_state.expected(key, now)} {"at any price" if usual else "marked up"}'
        logger.attr('LoopSale', shown)
        return out


def _ref(key):
    table, _, ident = key.partition(':')
    return table, int(ident)
