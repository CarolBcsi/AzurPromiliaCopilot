"""
果树, the fruit trees of the homestead: bought once at 栗栗花小铺, planted on 良田, harvested by the farm kibo for days.

From the game data (home_seeds, common_item, goods, journey_task_target, words):
- 栗栗花小铺 (HomeShop 200001) sells six seeds, each 永久限购 1, for 闪亮的硬币: 源脉 and 星语 for 5000
  (星识等级 20) and 50000 (30), 因子 for 50000 (25) and 100000 (45). The journey tasks
  种植X果树·一/二 ask for two trees of each.
- A tree grows on 良田 only (fieldType 3; 旱田: 「可以种植作物。无法种植果树。」): 星语 and 源脉 on one 良田 (2x2 m),
  因子 on a 2x2 block of four (its CSCropPlant names a main field and three followers).
- The seed item becomes the tree of its common_item.subId (310975 星语 58, 311914 源脉 88, 310970 因子 83).
- 星语 ripens in 24 h, then every 12 h: 18-20 淡味星语果 (100 kibo exp each). 源脉 and 因子 ripen in 48 h, then
  every 24 h: 6-10 青涩的源脉果 (kibo 源脉, the tree is its only source), 因子果 (kibo gene mutation). A tree takes 60
  water every 8 h; the kibo of the farm hut water and harvest it like the crops.
- A tree is planted by hand: on the field, the bottom bar holds the seeds, 播种 (WorldInteraction 5004) sows the one
  picked. 铲除 on the crop HUD clears a field: 「非果树类种子不会返还哦，一分钟之内，奇波不会在这块田上播种」.

The plan, like a player:
- buy the seeds the player level unlocks and the shop still sells, while the coins stay above the reserve of the seed
  shop (HomeFarm.CoinReserve plus a day of HomeFarm.DailySpend, the daily packs keep their money) and a 良田 can take
  the tree: the cheap ones first, then the scarcest fruit (源脉 > 因子 > 星语);
- the permanent limit is the receipt: the panel's 永久限购 is read before every purchase, a restart never buys twice;
- plant each seed held on an empty 良田, a new 良田 if the home level allows one, or (HomeFruitTree.ClearCrop) a 良田
  whose crop is cleared for it; the trees and where they stand are kept in config/<config>.fruit_trees.json.
"""
import re
from dataclasses import dataclass
from functools import cache

from alasio.logger import logger

from assets.home.scene.asset import SEED_SHOP_CHECK, SHOP_BUY, SHOP_COIN
from module.base.button import ClickButton
from module.config.config_file import ConfigFile
from module.ocr.keyword import names_of, normalize
from module.ocr.ocr import Ocr
from tasks.home.base import known_player_level
from tasks.home.keywords import HomeSeed, HomeShopGoods
from tasks.home.labour import labour_day
from tasks.home.scene import HomeBuild
from tasks.home.seed_shop import (
    OCR_PACK_COST, OCR_PACK_LIMIT_TEXT, OCR_PACK_NAME, OCR_SHOP_BALANCE, OCR_SHOP_GRID, SHOP_GRID, SHOP_LIST,
    HomeSeedShop, pack_named)
from tasks.item.keywords import Item
from tasks.map.interact import WorldInteract
from tasks.shop.ui import parse_limit

SEED_SHOP = 200001
# 持有N under the picture of the panel
OCR_FRUIT_HELD = Ocr((620, 586, 710, 612), name='OCR_FRUIT_HELD')
# HomeBuilding group of 良田
GOOD_FIELD = 2033
SHOP_CURRENCY = ('currency', 103)
FRUIT_CROP_TYPE = 3
# 良田 a tree of a size takes, a field is 2x2 m
FIELD_METRES = 2
# The fruit the account has no other source of first: 源脉果 (kibo 源脉), 因子果 (gene mutation), 星语果 (kibo exp)
SCARCITY = {'源脉果树': 0, '因子果树': 1, '星语果树': 2}


@dataclass(frozen=True)
class FruitGoods:
    goods: HomeShopGoods
    seed: HomeSeed
    item: Item

    @property
    def price(self):
        return self.goods.cost[2]

    @property
    def fields(self):
        return tree_fields(self.seed)

    @property
    def name(self):
        return self.goods.cn


def tree_fields(seed):
    """
    Returns:
        int: 良田 a tree takes, 1 for 星语 / 源脉 (2x2 m), 4 for 因子 (4x4 m)
    """
    width, height = tuple(seed.size or (FIELD_METRES, FIELD_METRES))
    return max(1, width // FIELD_METRES) * max(1, height // FIELD_METRES)


def tree_seed(item):
    """
    Args:
        item (Item | int): A seed item

    Returns:
        HomeSeed | None: The 1★ tree it grows into, None if it is no fruit-tree seed. The projection leaves
            HomeSeed.seed_item of the trees empty (their seeds are no field seed), the tree is the one named like the
            seed without 种子.
    """
    item = item if isinstance(item, Item) else Item.find_or_none(item)
    if item is None or not item.cn.endswith('种子'):
        return None
    crop = item.cn[:-2]
    for seed in HomeSeed.all():
        if seed.crop_type == FRUIT_CROP_TYPE and seed.star == 1 and seed.crop == crop:
            return seed
    return None


@cache
def fruit_goods():
    """
    Returns:
        list[FruitGoods]: The fruit-tree seeds of 栗栗花小铺, sold once each for 闪亮的硬币
    """
    out = []
    for goods in HomeShopGoods.instances.values():
        if goods.shop != SEED_SHOP or tuple(goods.cost[:2]) != SHOP_CURRENCY or goods.limit != 1:
            continue
        if goods.item[0] != 'common_item':
            continue
        item = Item.find_or_none(goods.item[1])
        seed = tree_seed(item) if item is not None else None
        if seed is not None:
            out.append(FruitGoods(goods, seed, item))
    return sorted(out, key=fruit_order)


def fruit_order(fruit):
    """
    Buy order: the cheap ones first, then the scarcest fruit.
    """
    return fruit.price, SCARCITY.get(fruit.seed.crop, len(SCARCITY)), fruit.goods.id


def fruit_of(goods_id):
    return next((f for f in fruit_goods() if f.goods.id == goods_id), None)


def fruit_items():
    """
    Returns:
        dict[int, FruitGoods]: Seed item id -> the cheapest goods of it, for its tree and size
    """
    out = {}
    for fruit in fruit_goods():
        out.setdefault(fruit.item.id, fruit)
    return out


def plan_fruit_buys(on_sale, coins, reserve, fields, level=999):
    """
    Seeds to buy now.

    Args:
        on_sale (list[FruitGoods]): Goods the shop still sells (永久限购 1)
        coins (int): 闪亮的硬币 owned
        reserve (int): Coins that stay after the purchases
        fields (int): 良田 that can take a tree now, less what the seeds held already take
        level (int): Player level, the goods unlock with it

    Returns:
        list[FruitGoods]: In buy order
    """
    budget = coins - reserve
    out = []
    for fruit in sorted(on_sale, key=fruit_order):
        if fruit.goods.player_level > level:
            continue
        if fruit.price > budget:
            logger.info(f'{fruit.name} {fruit.price}: coins {coins} would go below {reserve}')
            continue
        if fruit.fields > fields:
            logger.info(f'{fruit.name}: no room for {fruit.fields} 良田')
            continue
        out.append(fruit)
        budget -= fruit.price
        fields -= fruit.fields
    return out


def tree_room(good_cap, good_placed, trees, clear_crop, empty=0):
    """
    良田 that can take a tree.

    Args:
        good_cap (int): 良田 the home level allows
        good_placed (int): 良田 placed
        trees (list[int]): Seed items of the trees planted
        clear_crop (bool): If a crop may be cleared for a tree
        empty (int): 良田 known empty

    Returns:
        int:
    """
    items = fruit_items()
    taken = sum(items[item].fields for item in trees if item in items)
    new = max(good_cap - good_placed, 0)
    if clear_crop:
        return max(good_cap - taken, 0)
    return max(new + empty, 0)


def plant_order(held):
    """
    Args:
        held (dict[int, int]): Seed item -> fruit-tree seeds held

    Returns:
        list[FruitGoods]: One entry per seed to plant, the big trees first (a block of four is the hard one to find
            while the 良田 are free), then the buy order
    """
    items = fruit_items()
    out = []
    for item, count in held.items():
        fruit = items.get(item)
        if fruit is not None:
            out += [fruit] * max(count, 0)
    return sorted(out, key=lambda f: (-f.fields, fruit_order(f)))


class FruitRecord:
    """
    config/<config>.fruit_trees.json: the goods seen sold (bought by APC or the player before), the seeds held, the
    trees planted and where, the 良田 found.

        {"sold": [2010202], "seeds": {"310975": 1}, "trees": [[311914, -11.3, 22.1]], "fields": [[-11.3, 22.1]],
         "day": "2026-12-21"}
    """

    def __init__(self, config, folder=None):
        self.file = ConfigFile(config, 'fruit_trees', folder=folder)
        self.readonly = folder is None and bool(getattr(config, 'is_template_config', False))
        data = self.file.load() if (not self.readonly and self.file.exists()) else {}
        self.sold = [int(g) for g in data.get('sold', [])]
        self.trees = [(int(t[0]), float(t[1]), float(t[2])) for t in data.get('trees', [])]
        self.fields = [(float(f[0]), float(f[1])) for f in data.get('fields', [])]
        self.seeds = {int(k): int(v) for k, v in data.get('seeds', {}).items()}
        # the game day of the last trip, the sold-out goods may not show in the grid at all
        self.day = str(data.get('day', ''))

    def tree_items(self):
        return [item for item, _, _ in self.trees]

    def held(self):
        """
        Returns:
            dict[int, int]: Seed item -> fruit-tree seeds held: 持有N of the shop panel, plus what was bought and
                less what was planted since
        """
        return {item: n for item, n in self.seeds.items() if n > 0}

    def complete(self, level=999):
        """
        Returns:
            bool: If every seed the level unlocks is sold and none waits to be planted
        """
        unlocked = {f.goods.id for f in fruit_goods() if f.goods.player_level <= level}
        return unlocked <= set(self.sold) and not self.held()

    def save(self):
        if self.readonly:
            return
        self.file.save({'sold': sorted(set(self.sold)),
                        'trees': [list(t) for t in self.trees],
                        'fields': [list(f) for f in self.fields], 'day': self.day,
                        'seeds': {str(k): v for k, v in sorted(self.seeds.items())}})


def card_goods(text, truncated):
    """
    Args:
        text (str): A card title of the shop grid, normalised, without its ellipsis
        truncated (bool): If the title ended with an ellipsis

    Returns:
        str | None: CN name of the fruit-tree seed of the title
    """
    for name in dict.fromkeys(f.name for f in fruit_goods()):
        names = names_of(name)
        if text in names:
            return name
        if truncated and len(text) >= 3 and any(n.startswith(text) for n in names):
            return name
    return None


def card_prices(title, prices):
    """
    Args:
        title (tuple): Box of a card title
        prices (list[tuple[int, tuple]]): (price, box) of the numbers of the grid

    Returns:
        list[int]: The numbers under the title, at the bottom of its card (about 147 px lower); the coin icon before
            the price may read as a number of its own (live: 7)
    """
    x1, y1, x2, _ = title
    middle = (x1 + x2) / 2
    return [price for price, (px1, py1, px2, _) in prices
            if px1 - 60 <= middle <= px2 + 60 and 110 <= py1 - y1 <= 185]


def parse_held(text):
    """
    Returns:
        int: 「持有1」 -> 1, 0 if unread
    """
    res = re.search(r'(\d+)', text.replace(' ', ''))
    return int(res.group(1)) if res else 0


def goods_on_panel(name, cost):
    """
    Returns:
        FruitGoods | None: The goods of a name at a price: the same seed is sold twice, at two prices
    """
    return next((f for f in fruit_goods() if f.name == name and f.price == cost), None)


class FruitShop(HomeSeedShop):
    def fruit_cards(self):
        """
        Returns:
            list[tuple[FruitGoods, ClickButton]]: The fruit-tree cards in view, told apart by the price under each:
                the same seed is sold twice

        Pages:
            in: SEED_SHOP_CHECK
        """
        results = OCR_SHOP_GRID.detect_and_ocr(self.device.image)
        prices = []
        for result in results:
            text = result.ocr_text.replace(',', '').strip()
            if text.isdecimal():
                prices.append((int(text), result.box))
        out = []
        for result in results:
            raw = result.ocr_text.strip()
            truncated = raw.endswith(('.', '…'))
            name = card_goods(normalize(raw.rstrip('.…')), truncated)
            if name is None:
                continue
            x1, y1, x2, y2 = result.box
            # the picture under the title; a card cut by the bottom of the grid is no target (see seed_shop_card)
            if y1 + 110 > SHOP_GRID[3]:
                continue
            candidates = card_prices(result.box, prices)
            fruit = next((f for f in map(lambda p: goods_on_panel(name, p), candidates) if f is not None), None)
            if fruit is None:
                logger.info(f'Card {name} at {candidates}: not a fruit-tree goods')
                continue
            out.append((fruit, ClickButton((x1, y1 + 30, x2, y1 + 110), name=f'FRUIT_{fruit.goods.id}')))
        return out

    def fruit_panel(self, fruit, timeout=5):
        """
        Read the panel of the selected card until two reads in a row agree.

        Returns:
            tuple[int, int] | None: (left to buy, 0 when sold; seeds held: 持有N), None if the panel does not show
                the goods
        """
        last = None
        for _ in self.loop(skip_first=False, timeout=timeout):
            read = self.fruit_panel_read(fruit)
            if read is not None and read == last:
                return read
            last = read
        return None

    def fruit_panel_read(self, fruit):
        """
        Returns:
            tuple[int, int] | None: (left to buy, seeds held) on this screenshot, None if the panel does not show the
                goods or its limit is not read
        """
        image = self.device.image
        if not pack_named(normalize(OCR_PACK_NAME.ocr_single_line(image)), fruit.goods):
            return None
        period, left = parse_limit(OCR_PACK_LIMIT_TEXT.ocr_single_line(image))
        if period not in ('permanent', '') or left < 0:
            return None
        return left, parse_held(OCR_FRUIT_HELD.ocr_single_line(image))

    def fruit_scan(self, stop=None):
        """
        Read every fruit-tree card of the grid, from its start.

        Args:
            stop (FruitGoods): Stop on the card of these goods, left selected

        Returns:
            dict[int, tuple[int, int]]: Goods id -> (left to buy, seeds of it held) of the cards read

        Pages:
            in: SEED_SHOP_CHECK
            out: SEED_SHOP_CHECK
        """
        SHOP_LIST.drag_to_start(self, skip_first_screenshot=False)
        out = {}
        for _ in range(12):
            for fruit, card in self.fruit_cards():
                if fruit.goods.id in out:
                    continue
                self.device.click(card)
                read = self.fruit_panel(fruit)
                if read is None:
                    logger.warning(f'The panel of {fruit.name} {fruit.price} did not show')
                    continue
                logger.attr('FruitCard', f'{fruit.name} {fruit.price}: left {read[0]}, held {read[1]}')
                out[fruit.goods.id] = read
                if stop is not None and fruit == stop:
                    return out
            if not SHOP_LIST.drag(self):
                break
        return out

    def fruit_buy(self, fruit, reserve):
        """
        Buy one fruit-tree seed, its card selected.

        Returns:
            bool: If bought

        Pages:
            in: SEED_SHOP_CHECK, the card of the goods selected
            out: SEED_SHOP_CHECK
        """
        read = self.fruit_panel(fruit)
        cost = OCR_PACK_COST.ocr_single_line(self.device.image)
        if read is None or read[0] != 1 or cost != fruit.price:
            logger.warning(f'{fruit.name}: the panel reads {read} at {cost}, expected 1 left at {fruit.price}')
            self.bug_capture('fruit_panel')
            return False
        if not self.appear(SHOP_COIN):
            logger.error(f'Bug: {fruit.name} does not show the 闪亮的硬币 icon, buy nothing')
            self.bug_capture('fruit_coin')
            return False
        coins, _ = OCR_SHOP_BALANCE.ocr_single_line(self.device.image)
        if coins - fruit.price < reserve:
            logger.info(f'Coins {coins} - {fruit.price} would go below the reserve {reserve}')
            return False
        logger.info(f'Buy {fruit.name} for {fruit.price} 闪亮的硬币, coins {coins}')
        clicked = False
        for _ in self.loop(skip_first=False, timeout=12):
            if self.handle_reward():
                continue
            if not self.appear(SEED_SHOP_CHECK):
                continue
            if clicked:
                read = self.fruit_panel(fruit, timeout=2)
                if read is not None and read[1] == 0:
                    logger.info(f'Bought {fruit.name}')
                    return True
            if not clicked and self.appear_then_click(SHOP_BUY, interval=3):
                clicked = True
                continue
        if clicked:
            logger.warning(f'{fruit.name}: the purchase is not confirmed, the next run reads the shop again')
            self.bug_capture('fruit_buy')
        return False


class HomeFruitTree(FruitShop, HomeBuild, WorldInteract):
    def fruit_reserve(self):
        """
        Returns:
            int: Coins that stay: the reserve of the seed shop and a day of its daily packs
        """
        conf = self.config.HomeFarm
        return int(conf.CoinReserve) + int(conf.DailySpend)

    def fruit_room(self, record):
        """
        Returns:
            int: 良田 that can take a tree, less what the seeds held already take
        """
        level = self.home_level()
        cap = level.cap(GOOD_FIELD) if level is not None else 0
        # the hub counts 未开垦 of both soils; the 良田 are cultivated first (HomeBuild)
        placed = max(cap - self.hub_chips.get('plots', 0), 0)
        room = tree_room(cap, placed, record.tree_items(), bool(self.config.HomeFruitTree.ClearCrop))
        held = sum(f.fields for f in plant_order(record.held()))
        logger.attr('FruitRoom', f'{room} 良田 of {cap}, {held} for the seeds held')
        return room - held

    def fruit_shop(self, record):
        """
        Read the fruit-tree cards, buy what plan_fruit_buys() picks.

        Returns:
            list[FruitGoods]: Bought

        Pages:
            in: the homestead scene
            out: the homestead scene
        """
        logger.hr('Fruit tree shop', level=2)
        if not self.seed_shop_open():
            return []
        bought = []
        cards = self.fruit_scan()
        for goods, (left, _) in cards.items():
            if left == 0 and goods not in record.sold:
                record.sold.append(goods)
        for goods, (_, held) in cards.items():
            record.seeds[fruit_of(goods).item.id] = held
        record.save()
        on_sale = [fruit_of(goods) for goods, (left, _) in cards.items() if left > 0]
        coins, _ = OCR_SHOP_BALANCE.ocr_single_line(self.device.image)
        reserve = self.fruit_reserve()
        plan = plan_fruit_buys(on_sale, coins, reserve, self.fruit_room(record),
                               level=known_player_level(self.config))
        logger.attr('FruitPlan', [f'{f.name} {f.price}' for f in plan])
        for fruit in plan:
            if self.fruit_scan(stop=fruit).get(fruit.goods.id, (0, 0))[0] != 1:
                continue
            if self.fruit_buy(fruit, reserve):
                record.sold.append(fruit.goods.id)
                record.seeds[fruit.item.id] = record.seeds.get(fruit.item.id, 0) + 1
                record.save()
                bought.append(fruit)
        self.seed_shop_close()
        logger.attr('FruitBought', [f.name for f in bought])
        return bought

    def fruit_trees(self):
        """
        Buy the fruit-tree seeds and plant them, once a game day while something is left to buy or to plant.

        Returns:
            int: Trees planted

        Pages:
            in: Any
            out: page_main in the open world if the scene was entered
        """
        record = FruitRecord(self.config)
        level = known_player_level(self.config)
        if record.complete(level):
            return 0
        today = labour_day()
        if record.day == today and not record.held():
            return 0
        logger.hr('Fruit trees', level=1)
        lock = self.seed_shop_acquire()
        if lock is None:
            return 0
        try:
            self.scene_enter()
            self.fruit_shop(record)
            planted = self.fruit_plant_all(record)
            record.day = today
            record.save()
            self.scene_leave()
        finally:
            lock.release()
        return planted
