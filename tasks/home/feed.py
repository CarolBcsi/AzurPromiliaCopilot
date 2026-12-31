import math
import re
from functools import cache

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.food.asset import FOOD_STAR
from module.base.button import ClickButton
from module.ocr.ocr import Digit, DigitCounter, Ocr
from tasks.base.page import page_home, page_home_food
from tasks.home.base import home_arg, home_coin_guide, home_hours
from tasks.home.keywords import HomeCooking, HomeFood, HomeLevel
from tasks.home.strip import HomeStrip, icon_family
from tasks.item.keywords import Item

# "饱腹值 25/12400" at the top of the food table
OCR_FOOD_SATIETY = DigitCounter((585, 149, 696, 176), name='OCR_FOOD_SATIETY')
# Inventory of the food table
FOOD_STRIP = (95, 550, 1110, 680)
# y range of the stars under a food icon
FOOD_STAR_BAND = (636, 650)
# Label "饱腹值+25" on top of a stack, x relative to the middle of the cell
FOOD_LABEL = (-44, 565, 44, 585)
REGEX_LABEL = re.compile(r'\+(\d+)')
# Count of the last whole slot of the strip at its start, the 8th
OCR_FOOD_LAST = Digit((945, 650, 1025, 671), name='OCR_FOOD_LAST')


@cache
def food_options():
    """
    Returns:
        list[HomeFood]: Every food with an icon, the choices of HomeFeed.Foods
    """
    out = []
    for food in HomeFood.all():
        item = Item.find_or_none(food.id)
        if item is not None and item.icon_file:
            out.append(food)
    return out


@cache
def food_icons():
    """
    Returns:
        dict[str, ItemIcon]: One icon per kind of food, game icon path -> ItemIcon
    """
    return icon_family(Item.find(food.id) for food in food_options())


@cache
def food_stars():
    """
    Returns:
        dict[int, int]: Food id -> stars, the quality of the cooking pot (普通 1 to 臻品 5).
            Foods that are not cooked have no stars.
    """
    return {item: quality for recipe in HomeCooking.all() for quality, _, item in recipe.variants}


# A working kibo spends 1 satiety every 576 s on gathering/ranch/hatchery jobs (HomeLaborJob = 6.25/h)
KIBO_SATIETY_PER_HOUR = 6.25
FEED_MARGIN = 1.5
# So much of the capacity is a full table. Whole foods only go on it and the kibo eat on, the last of it is never
# reached: with 30700 as the target a dish of 103 was tapped at 30641 until GameTooManyClickError, twice, and the visits
# ended there (live 12-26 14:49). The smallest table holds 3000 and the biggest food gives 110: below this one fits
FEED_FULL = 0.95
# What the table holds on top of HomeLevel.table_food_max (12100 to 32700 seen)
TABLE_BASE = 3000
# Taps in a row that lay nothing: the table takes no more
FEED_MISSES = 2
# Extra satiety buffer so a mid/high production batch does not empty the table and trigger the -40% fatigue penalty
PRODUCTION_SATIETY_BUFFER = 600
# 野果鉴别 can raise common wild fruit from +1 to +2. The inventory label is the live value.
GUIDE_WILD_FRUITS = frozenset({306000, 306001, 306002, 306003, 306004, 306006, 306012})
# Buff of 高能量饮食法: the satiety of the table food +10%, the labels of the inventory show the raised value
# (live 2026-12-20: 普通小份波波饼 +55 for 50 in the data, every stack was unknown and the table ran empty)
SATIETY_BUFF = 1047


@cache
def satiety_boosts():
    """
    Returns:
        tuple[int, ...]: Raises of the food satiety a label may show, in ‱: none, and each technology that raises it
    """
    from tasks.home.keywords import HomeTechnology
    out = {0}
    for tech in HomeTechnology.all():
        if SATIETY_BUFF in tech.buffs and str(tech.buff_params).isdigit():
            out.add(int(tech.buff_params))
    return tuple(sorted(out))


@cache
def table_capacities():
    """
    Returns:
        frozenset[int]: What the table can hold, of every home level
    """
    return frozenset(TABLE_BASE + level.table_food_max for level in HomeLevel.all())


def table_goal(target, total):
    """
    Args:
        target (int): HomeFeed.feed_target()
        total (int): Capacity of the table

    Returns:
        int: Satiety to fill the table to
    """
    return min(target, int(total * FEED_FULL))


def chosen_dishes(config):
    """
    Returns:
        list[HomeCooking]: HomeCook.Recipe, the dishes the player has cooked, in their order. For every task
    """
    names = config.cross_get('HomeCook', 'HomeCook', 'Recipe', default=()) or ()
    if isinstance(names, str):
        names = names.split('>')
    dishes = [HomeCooking.find_or_none(name.strip()) for name in names if name.strip()]
    return list(dict.fromkeys(dish for dish in dishes if dish is not None))


def dish_satiety(recipe):
    """
    Args:
        recipe (HomeCooking):

    Returns:
        int: Satiety the plain quality of a dish gives the table, 0 if it is no food for it
    """
    food = HomeFood.find_or_none(recipe.variants[0][2]) if recipe.variants else None
    return food.pet_satiety if food is not None else 0


def satiety_fits(food_satiety, label):
    """
    Args:
        food_satiety (int): HomeFood.pet_satiety
        label (int): The satiety on the label of a stack

    Returns:
        bool: If the label is the food's satiety, raised or not by a technology (rounded either way)
    """
    if food_satiety <= 0 or label <= 0:
        return False
    for boost in satiety_boosts():
        raised = food_satiety * (10000 + boost) / 10000
        if math.floor(raised) <= label <= math.ceil(raised):
            return True
    return False


class HomeFeed(HomeStrip):
    # What find_food() knows since the page was opened: the foods on the strip, if it was seen to its end, and which way
    # the rest of it lies from where it stands
    food_seen = ()
    food_whole = False
    food_forward = True
    # The home level on record is not the one of this homestead: too high a one would refuse every read of the table
    level_wrong = False

    def feed_allowed_foods(self):
        """
        Returns:
            list[HomeFood]: Foods the user allows, in the order they are used
        """
        options = food_options()
        foods = [HomeFood.find(name) for name in home_arg(self.config, 'HomeFeed', 'Foods', ())]
        return [food for food in foods if food in options]

    def get_food_satiety(self):
        """
        Returns:
            tuple[int, int]: (current, capacity)
        """
        current, _, total = OCR_FOOD_SATIETY.ocr_single_line(self.device.image)
        # As on the hub, a missing digit of the capacity would make the table look full too soon.
        level = self.home_level()
        if not 0 <= current <= total:
            return 0, 0
        if level is not None and total < level.table_food_max and not (
                self.level_wrong and total in table_capacities()):
            return 0, 0
        return current, total

    def get_stack_satiety(self, button):
        """
        Args:
            button (ClickButton): Icon of a stack

        Returns:
            int: Satiety of one food of the stack, from its label "饱腹值+25", 0 if unreadable
        """
        ocr = Ocr(self.stack_area(button, FOOD_LABEL), name='OCR_FOOD_LABEL')
        # "饱腹值+25+", the label has a + ornament on its ends
        result = REGEX_LABEL.search(ocr.ocr_single_line(self.device.image))
        return int(result.group(1)) if result else 0

    def food_stacks(self, icon, buttons=None):
        """
        The stacks of one kind of food on the table inventory and which food each is.
        The kind is in the icon, the quality in the satiety label and in the stars under the icon.

        Args:
            icon (ItemIcon): An icon of food_icons()
            buttons (list[ClickButton] | None): Its stacks if they were found already

        Returns:
            list[tuple[ClickButton, HomeFood]]: From left to right, stacks that cannot be told apart are left out
        """
        kind = [food for food in food_options() if Item.find(food.id).icon == icon.item.icon]
        stacks = []
        guide = home_coin_guide(self.config)
        if buttons is None:
            buttons = self.strip_stacks(icon, list(food_icons().values()), FOOD_STRIP)
        for button in buttons:
            satiety = self.get_stack_satiety(button)
            foods = [food for food in kind if satiety_fits(food.pet_satiety, satiety)]
            if guide and satiety == 2:
                foods += [food for food in kind if food.id in GUIDE_WILD_FRUITS and food not in foods]
            elif guide:
                foods = [food for food in foods if food.id not in GUIDE_WILD_FRUITS]
            if len(foods) > 1:
                # several qualities give the same satiety, e.g. +100
                stars = self.strip_stars(FOOD_STAR, button, FOOD_STAR_BAND)
                foods = [food for food in foods if food_stars().get(food.id, 0) == stars]
            if len(foods) == 1:
                stacks.append((button, foods[0]))
            else:
                logger.warning(f'Unknown stack of {icon.item.cn} at {button.area}, satiety +{satiety}')
        return stacks

    def food_stack(self, food):
        """
        Args:
            food (HomeFood):

        Returns:
            ClickButton | None: The stack of the food in the view of the table inventory
        """
        icon = food_icons()[Item.find(food.id).icon]
        for button, found in self.food_stacks(icon):
            if found == food:
                return button
        return None

    def food_view(self, foods):
        """
        One search of the view for all of them: 20 foods of four kinds, one after the other, took 19 s of a busy host.

        Args:
            foods (list[HomeFood]):

        Returns:
            dict[HomeFood, ClickButton]: The first stack of each in the view of the table inventory
        """
        icons = food_icons()
        kinds = {Item.find(food.id).icon for food in foods}
        view = {}
        for icon, buttons in self.strip_view(
                [icons[path] for path in icons if path in kinds], list(icons.values()), FOOD_STRIP).items():
            for button, food in self.food_stacks(icon, buttons):
                view.setdefault(food, button)
        return view

    def find_food(self, foods):
        """
        The best food on the strip. One walk along the strip tells what is there, after that the way leads straight to
        the food: a walk for each of 27 taps took 35 to 50 s each time (live 12-26 14:49).

        Args:
            foods (list[HomeFood]): Allowed foods, in the order they are used

        Returns:
            tuple[HomeFood, ClickButton | None] | None: The best of them on the strip and its stack, in view. The stack
                is None if food was seen and not found again, the whole is None if none was seen: on the whole strip,
                unless `strip_lost`.

        Pages:
            in: page_home_food
        """
        self.strip_lost = False
        if not foods:
            return None
        if not self.food_whole:
            button = self.food_walk(foods)
            if button is not None:
                return foods[0], button
        lost = None
        for food in foods:
            if food not in self.food_seen:
                continue
            button = self.food_go(food)
            if button is not None:
                return food, button
            logger.warning(f'{food.cn} was seen on the strip and is not found again')
            # another food is better than a table that runs empty
            self.food_seen.remove(food)
            lost = lost or food
        return (lost, None) if lost is not None else None

    def food_forget(self):
        """The page was opened: the strip is at its start, and nobody knows what is on it"""
        self.food_seen, self.food_whole, self.food_forward = [], False, True

    def food_used(self, food):
        """The whole stack went on the table. The strip is made anew without it then, and is at its start"""
        if food in self.food_seen:
            self.food_seen.remove(food)
        self.food_forward = True

    def food_walk(self, foods):
        """
        Note what is on the strip, up to its end or to the best food.

        Args:
            foods (list[HomeFood]): As in find_food()

        Returns:
            ClickButton | None: The stack of the first of them, where the walk ended
        """
        for step in range(11):
            view = self.food_view(foods)
            self.food_seen = [*self.food_seen, *(food for food in view if food not in self.food_seen)]
            if foods[0] in view:
                return view[foods[0]]
            if step == 0 and not OCR_FOOD_LAST.ocr_single_line(self.device.image):
                # one view holds them all
                self.food_whole = True
                break
            if not self.strip_drag(FOOD_STRIP, forward=True):
                self.food_whole = not self.strip_lost
                break
        else:
            self.food_whole = True
        self.food_forward = False
        logger.attr('FoodSeen', [food.cn for food in self.food_seen])
        return None

    def food_go(self, food):
        """
        Drag the strip until a food is in view. Drags are not of the same length, so none is counted (live 12-26 09:04,
        five stacks of food taken for none).

        Args:
            food (HomeFood): Seen by food_walk()

        Returns:
            ClickButton | None: Its stack, None if it is nowhere on the strip
        """
        # the second way only if it was missed on the first
        for forward in (self.food_forward, not self.food_forward):
            for _ in range(10):
                view = self.food_view([food])
                if food in view:
                    return view[food]
                if not self.strip_drag(FOOD_STRIP, forward=forward):
                    break
        return None

    def feed_table(self, target, foods, *, capacity=None):
        """
        Put whole food stacks on the table until satiety reaches the target, or the table is full.
        One click on a stack puts all of it, as much as fits. The satiety rises in one step, 0.2 to 2.7 s after it (32
        times 12-22 to 12-26).

        Args:
            target (int): Satiety to reach
            foods (list[HomeFood]): Allowed foods in order
            capacity (int | None): Capacity read on the hub, 0 if unreadable, None for a fixed target

        Returns:
            int: Stacks the table took

        Pages:
            in: page_home_food
            out: page_home_food
        """
        self.food_forget()
        left = list(foods)
        fed = 0
        food, seen = None, 0
        # the last stack is still on its way to the table, taps in a row that laid nothing
        flying, missed = False, 0
        wait = Timer(5, count=10)
        current, total = 0, 0
        unread = Timer(5, count=10)
        unread.reset()
        for _ in self.loop(skip_first=False):
            if not self.on_page(page_home_food):
                unread.reset()
                continue
            current, total = self.get_food_satiety()
            if total <= 0 or current > total:
                # counter still fading in
                if not unread.reached():
                    continue
                if self.level_wrong:
                    logger.warning('The satiety of the table is not read, nothing is put on it')
                    break
                logger.warning(f'The table is smaller than one of home level {self.config.HomeLevel.Value}, or its '
                               f'satiety is not read: a table of any home level counts now')
                self.level_wrong = True
                unread.reset()
                continue
            unread.reset()
            if capacity is not None and total != capacity:
                # The table itself may be the first readable counter of the visit.
                self.hub_satiety = current, total
                capacity = total
                target = self.feed_target()
            if food is not None and current > seen:
                self.food_laid(food, current - seen)
                if food in left:
                    # a food has one stack, and below the goal all of it fits
                    left.remove(food)
                    self.food_used(food)
                    fed += 1
                flying, missed = False, 0
            seen = current
            if flying:
                # the kibo eat meanwhile, less than before is no stack that arrived
                if not wait.reached():
                    continue
                flying = False
                missed += 1
                if missed >= FEED_MISSES:
                    logger.warning(f'Satiety {current}/{total}, the table takes no more {food.cn}')
                    break
            goal = table_goal(target, total)
            if current >= goal:
                logger.info(f'Satiety {current}/{total} reached {goal}, target {target}')
                break
            found = self.find_food(left)
            if found is None:
                logger.info('No allowed food left')
                if not self.strip_lost:
                    self.food_out(foods)
                break
            if found[1] is None:
                break
            food, button = found
            logger.info(f'Satiety {current}/{total} < {goal}, feed {food.cn}')
            # the kibo ate during the look over the strip, up to 40 s
            seen = self.get_food_satiety()[0] or seen
            self.device.click(button)
            flying = True
            wait.reset()
        self.record_satiety(current, total)
        self.hub_satiety = current, total
        return fed

    def food_laid(self, food, satiety):
        """
        For the record of the home loop: `food` of the bag gave the table so much.

        Args:
            food (HomeFood):
            satiety (int):
        """

    def food_out(self, foods):
        """
        For the record of the home loop: none of them is in the bag.

        Args:
            foods (list[HomeFood]):
        """

    def table_dishes(self):
        """
        Returns:
            list[HomeCooking]: The dishes HomeFeed.Foods allows on the table, in its order. None with the feeding off
        """
        if not home_arg(self.config, 'HomeFeed', 'Enable', True):
            return []
        foods = [food.id for food in self.feed_allowed_foods()]
        recipe_of = {item: recipe for recipe in HomeCooking.all() for _, _, item in recipe.variants}
        return list(dict.fromkeys(recipe_of[food] for food in foods if food in recipe_of))

    def dishes_for_table(self):
        """
        What the pot makes, and which of it is for the table: two feeds of it, whatever HomeCook.TargetStock says.
        A single dish always was, allowed on the table or not. Without a chosen dish the pot makes the food of the
        table alone.

        Returns:
            tuple[list[HomeCooking], set[HomeCooking]]: In the order of cooking, those for the table
        """
        chosen, table = chosen_dishes(self.config), self.table_dishes()
        if not chosen:
            return table, set(table)
        feeds = set(chosen if len(chosen) == 1 else table) & set(chosen)
        return chosen, {dish for dish in feeds if dish_satiety(dish)}

    def dish_target(self, recipe, satiety=0):
        """
        Args:
            recipe (HomeCooking):
            satiety (int): What the table still wants of it, 0 for a dish that is not for the table

        Returns:
            int: Dishes to have: HomeCook.TargetStock if the player chose it, more if the table needs more
        """
        stock = 0
        if recipe in chosen_dishes(self.config):
            stock = self.config.cross_get('HomeCook', 'HomeCook', 'TargetStock', default=20)
        each = dish_satiety(recipe)
        return max(stock, math.ceil(satiety / each)) if each and satiety > 0 else stock

    def dish_targets(self):
        """
        Returns:
            dict[HomeCooking, int]: Dish -> how many to have, in the order of cooking, before anyone looked at what is
                there. The first one for the table takes all of what the table needs
        """
        dishes, feeds = self.dishes_for_table()
        rest = self.feed_stock() if feeds else 0
        out = {}
        for dish in dishes:
            out[dish] = self.dish_target(dish, rest if dish in feeds else 0)
            if dish in feeds:
                rest = 0
        return out

    def feed_workers(self):
        level = self.home_level()
        return level.worker_max - self.hub_chips.get('workers', 0) if level is not None else 0

    def feed_rate(self):
        """
        The kibo working the production rows eat per piece made, far more than the jobs of the model: the rate measured
        between two reads of the hub counts.

        Returns:
            float: Satiety the working kibo eat an hour
        """
        return max(self.feed_workers() * KIBO_SATIETY_PER_HOUR, self.satiety_rate())

    def table_state(self):
        """
        Returns:
            tuple[int, int]: (current, capacity) of the table, the last one on record if the hub was not read
        """
        current, total = self.hub_satiety
        if not total:
            current, total = self.config.HomeSatiety.Value or 0, self.config.HomeSatiety.Total or 0
        return (current, total) if 0 <= current <= total else (0, 0)

    def feed_percent(self):
        """
        Returns:
            int: HomeFeed.TargetPercent as satiety, 0 if it is off or the capacity was never read
        """
        percent = home_arg(self.config, 'HomeFeed', 'TargetPercent', 0)
        return math.ceil(self.table_state()[1] * percent / 100) if percent else 0

    def feed_need(self):
        """
        What the working kibo eat until the next run, with a margin, and at least HomeFeed.TargetSatiety. A kibo eats
        by itself at the table when hungry, an empty table stops the work.

        Returns:
            int:
        """
        workers = self.feed_workers()
        # until the next feed of the Home task; HomeCook reads it too
        rate = self.feed_rate()
        need = int(rate * home_hours(self.config) * FEED_MARGIN)
        if workers > 0 and not home_coin_guide(self.config):
            need += PRODUCTION_SATIETY_BUFFER
        target = max(home_arg(self.config, 'HomeFeed', 'TargetSatiety', 1000), need)
        logger.attr('FeedTarget', f'{target} ({workers} workers, {rate:.0f}/h)')
        return target

    def feed_target(self):
        """
        Returns:
            int: Satiety the table should hold, feed_need() or HomeFeed.TargetPercent
        """
        need, percent = self.feed_need(), self.feed_percent()
        if percent > need:
            logger.attr('FeedPercent', percent)
        return max(need, percent)

    def feed_stock(self):
        """
        Food to have for the table: two feeds. TargetPercent is filled up once, the kibo do not eat it at every feed:
        only what the table lacks of it counts.

        Returns:
            int: Satiety
        """
        need, percent = self.feed_need(), self.feed_percent()
        return need + max(need, percent - self.table_state()[0] if percent else 0)

    def table_low(self):
        """
        Returns:
            bool: If the table holds less than the feed target, as the hub or the food page read it last. True if it
                is not read: feed() looks at the table itself
        """
        current, total = self.hub_satiety
        return total <= 0 or current < table_goal(self.feed_target(), total)

    def table_hours(self):
        """
        Returns:
            float | None: Hours until the table is empty, None if it is not read or nobody eats
        """
        current, total = self.hub_satiety
        rate = self.feed_rate()
        return current / rate if total > 0 and rate > 0 else None

    def food_ready(self):
        """
        Returns:
            int | None: Seconds until the food at work is done, None if nobody knows or it is too little for a visit
        """
        return None

    def feed(self):
        """
        Pages:
            in: Any
            out: page_home or page_home_food
        """
        logger.hr('Home feed', level=1)
        foods = self.feed_allowed_foods()
        if not foods:
            logger.info('No food allowed, skip feeding')
            return 0
        self.ui_ensure(page_home)
        current, total = self.hub_satiety = self.get_hub_satiety()
        self.record_satiety(current, total)
        target = self.feed_target()
        if total > 0:
            goal = table_goal(target, total)
            if current >= goal:
                logger.info(f'Satiety {current}/{total} already reached {goal}, target {target}')
                return 0
        self.ui_goto(page_home_food)
        # the inventory slides in with the page
        self.wait_until_stable(ClickButton(FOOD_STRIP, name='FOOD_STRIP'))
        return self.feed_table(target, foods, capacity=total)
