"""
The day plan of 家园循环模式: how many of what the homestead makes a day for the most coins, and what a visit does for
it. Pure functions over the catalog (tasks/home/loop/catalog.py) and what was read; every amount is under the key of
the first star.

The rates are a linear program: plot hours, seconds and rows of the stations, crops and ores that come in and the
satiety the crafts use are what a day has, the sales are what it is for. The numbers of the rules (buffers, hold days)
come from a simulation of three homes over two weeks with the visits of 12-15 to 12-22.
"""
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

# Satiety an hour the kibo eat beside the crafts: the mines, the farm and the ranch pay theirs by the hour. 75 to 120
# with CRAFT_SATIETY over 65 h of table reads, 12-21..25
BASE_SATIETY = 100
# What a satiety is worth to the stations, coins: without food they work 40 % of the bonus of their kibo
SATIETY_WORTH = 40
# Part of the day a station and a plot can work
STATION_USE, PLOT_USE = 0.95, 0.97
# A stock above the orders' share is used up over this many days
HOLD_DAYS = 7
# Visits a day the rows are planned for
VISITS = 6
# Orders' worth of 高级 goods that lie ready
SENIOR_READY = 1.5
# Coins the sale of a week brings at most (the counter of the page of 货品出售), and hours before Monday 04:00 the goods
# go that the next week has no room for
WEEK_SALES = 10_000_000
WEEK_END = 18
WEEK_HOURS = 168
# A good waits for a marked-up day until one had this chance to come
WAIT_SURE = 0.9
# The same with HomeLoop.SaleWait long. Simulated over ten weeks that brings 1 to 2 % more, 0 in the first four
WAIT_LONG = 0.9999
# Days of measured production without which nobody knows if the next week has room
MEASURED_LEAST = 3
# From so many on the measured days are a whole week, HomeDaily.measured() has six of them and today
MEASURED_WHOLE = 6
# Weeks of sales that may lie ready. What a week cannot sell is sold in one with less: a plan that stops at the 10
# million of the week itself brought 7 to 18 % less in four simulated weeks
WEEKS_READY = 2
# Open orders whose chains are started first
ORDERS_FIRST = 4


@dataclass
class DayPlan:
    """Amounts a day"""
    # Recipe key -> pieces
    rate: dict = field(default_factory=dict)
    # crop key -> seeds to buy, the ones with the most plot hours first
    seeds: dict = field(default_factory=dict)
    # key -> pieces eaten / bought
    feed: dict = field(default_factory=dict)
    buy: dict = field(default_factory=dict)
    # Satiety and coins a day
    satiety: float = 0.
    coins: float = 0.
    # Item key -> coins one more of it a day would bring
    worth: dict = field(default_factory=dict)
    # HomeBuilding id -> coins a day lost without a kibo in it, see gather.coins_lost()
    lost: dict = field(default_factory=dict)
    # Coins a day of what comes in alone: `coins` uses up the stock of today and is no income to count on
    lasting: 'float | None' = None
    # Coins a day of new goods that can still be sold, see WEEKS_READY
    room: float = 0.


@dataclass
class HomeStock:
    """What was read, as the rules need it"""
    # key -> amount
    stock: dict = field(default_factory=dict)
    # key -> amount a day that comes in by itself (ores, ranch goods)
    inflow: dict = field(default_factory=dict)
    # Plots placed, plot hours of the seeds in the queue
    plots: int = 0
    queue_hours: float = 0.
    # crop key -> seeds left in the shop today, all of them if not in it
    packs: dict = field(default_factory=dict)
    # key -> ingredients left in the shop this week
    basket: dict = field(default_factory=dict)
    # Satiety on the table and the most it holds
    table: int = 0
    table_max: int = 0
    # HomeBuilding id -> [(recipe key, amount), ...] of the rows, and rows free
    rows: dict = field(default_factory=dict)
    free: dict = field(default_factory=dict)
    # [(name, {key: amount}, coins)]
    orders: list = field(default_factory=list)
    # Coins the week's sales took, hours since Monday 04:00
    sold: int = 0
    week_hour: float = 0.
    # key -> days a good that may be sold is there
    waited: dict = field(default_factory=dict)


class Program:
    """max c x, A x <= b, x >= 0 with b >= 0, named rows and columns"""

    def __init__(self):
        # row -> what one more of it is worth, after solve()
        self.worth = {}
        self.limits = {}
        self.columns = []

    def limit(self, row, value):
        self.limits[row] = max(float(value), 0.)

    def column(self, name, coins, uses, most=None):
        """
        Args:
            name (tuple): Unique
            coins (float): A unit
            uses (dict): row -> amount a unit uses, below 0 what it brings
            most (float | None): Units at most
        """
        if most is not None:
            row = ('most', name)
            self.limit(row, most)
            uses = {**uses, row: 1.}
        self.columns.append((name, coins, uses))

    def solve(self):
        """
        Returns:
            dict[tuple, float]: Column -> units
        """
        at = {row: i for i, row in enumerate(self.limits)}
        matrix = np.zeros((len(at), len(self.columns)))
        for j, (_, _, uses) in enumerate(self.columns):
            for row, amount in uses.items():
                matrix[at[row], j] += amount
        scale = np.maximum(np.abs(matrix).max(axis=1, initial=0.), 1e-9)
        units, worth = simplex(np.array([coins for _, coins, _ in self.columns], float), matrix / scale[:, None],
                        np.array(list(self.limits.values()), float) / scale)
        self.worth = {row: float(worth[i] / scale[i]) for row, i in at.items()}
        return {name: float(x) for (name, _, _), x in zip(self.columns, units)}


def simplex(coins, matrix, limits, steps=5000):
    """
    The tableau method, 200 rows of a home take some tens of steps.

    Args:
        coins (np.ndarray): (n,)
        matrix (np.ndarray): (m, n)
        limits (np.ndarray): (m,), none below 0
        steps (int):

    Returns:
        tuple[np.ndarray, np.ndarray]: Units (n,), and what one more of each limit is worth (m,)
    """
    m, n = matrix.shape
    table = np.zeros((m + 1, n + m + 1))
    table[:m, :n] = matrix
    table[:m, n:n + m] = np.eye(m)
    # rows with nothing in them would make it go in circles
    table[:m, -1] = limits + 1e-7 * np.arange(1, m + 1)
    table[-1, :n] = -coins
    basis = np.arange(n, n + m)
    still = 0
    for _ in range(steps):
        costs = table[-1, :-1]
        if costs.min() > -1e-7:
            break
        enter = int(np.argmin(costs)) if still < 50 else int(np.argmax(costs < -1e-7))
        column = table[:m, enter]
        able = column > 1e-9
        if not able.any():
            raise ValueError(f'Home day plan without a limit, column {enter}')
        leave = int(np.argmin(np.where(able, table[:m, -1] / np.where(able, column, 1.), np.inf)))
        before = table[-1, -1]
        table[leave] /= table[leave, enter]
        factor = table[:, enter].copy()
        factor[leave] = 0.
        table -= np.outer(factor, table[leave])
        basis[leave] = enter
        still = still + 1 if table[-1, -1] <= before + 1e-9 else 0
    units = np.zeros(n + m)
    units[basis] = table[:m, -1]
    return np.maximum(units[:n], 0.), np.maximum(table[-1, n:n + m], 0.)


def day_plan(home, catalog, keep=None, hold=HOLD_DAYS):
    """
    What the homestead can turn into the most coins a day.

    Args:
        home (HomeStock):
        catalog (Catalog):
        keep (dict[str, int] | None): Amounts that are not to be used
        hold (int): Days a stock above that is used up over

    Returns:
        DayPlan:
    """
    keep = keep or {}
    program = Program()
    program.limit('plots', home.plots * 24 * PLOT_USE - home.queue_hours / 2)
    program.limit('satiety', 0)
    program.limit('base', BASE_SATIETY * 24 * catalog.eats)
    have = defaultdict(float, home.inflow)
    for key, amount in home.stock.items():
        have[key] += max(amount - max(catalog.demand.get(key, 0), keep.get(key, 0)), 0) / hold
    ready = sum(max(n - catalog.demand.get(k, 0), 0) * catalog.best_price(k) for k, n in home.stock.items()
                if catalog.sold(k))
    room = max(WEEKS_READY * WEEK_SALES - ready, 0) / 7
    program.limit('week', room)
    for building, count in catalog.buildings.items():
        rows = home_rows(building)
        program.limit(('time', building), 86400 * count * STATION_USE)
        program.limit(('rows', building), rows * count * VISITS)
    for key, crop in catalog.crops.items():
        program.column(('seeds', key), -crop.cost, {'plots': crop.hours, ('item', key): -crop.crops},
                       most=home.packs.get(key, crop.seeds))
        have[key] += 0
    for key, recipe in catalog.recipes.items():
        uses = defaultdict(float, {('time', recipe.building): recipe.seconds, 'satiety': recipe.satiety,
                                   ('rows', recipe.building): 1 / recipe.limit})
        uses['item', recipe.output] -= recipe.yields
        have[recipe.output] += 0
        for item, amount in recipe.materials:
            uses['item', item] += amount
            have[item] += 0
        if catalog.sold(recipe.output):
            uses['week'] += recipe.yields * catalog.best_price(recipe.output)
        program.column(('rate', key), 0., uses)
    for item, coins in catalog.shop.items():
        if item in have:
            program.column(('buy', item), -coins, {('item', item): -1.}, most=home.basket.get(item, 999) / 7)
    for item in have:
        program.limit(('item', item), have[item])
        if item in catalog.foods:
            program.column(('feed', item), 0., {('item', item): 1., 'satiety': -catalog.foods[item]})
        if catalog.sold(item):
            program.column(('sell', item), catalog.best_price(item), {('item', item): 1.})
    program.column(('base', ''), SATIETY_WORTH, {'satiety': 1., 'base': 1.})
    units = program.solve()

    plan = DayPlan(room=room)
    coins = {name: c for name, c, _ in program.columns}
    plan.coins = sum(units[name] * coins[name] for name in units if name[0] != 'base')
    parts = {'rate': {}, 'seeds': {}, 'feed': {}, 'buy': {}, 'sell': {}, 'base': {}}
    for (kind, name), amount in units.items():
        if amount > 0.05:
            parts[kind][name] = amount
    plan.rate, plan.feed = parts['rate'], parts['feed']
    plan.worth = {row[1]: round(w, 2) for row, w in program.worth.items() if row[0] == 'item' and w >= 0.01}
    for item, amount in catalog.senior.items():
        maker = catalog.maker(item)
        lack = SENIOR_READY * amount - home.stock.get(item, 0)
        if maker is not None and lack > 0:
            plan.rate[maker.key] = max(plan.rate.get(maker.key, 0.), lack)
    plan.satiety = BASE_SATIETY * 24 * catalog.eats + sum(catalog.recipes[k].satiety * v for k, v in plan.rate.items())
    plan.seeds = {k: math.ceil(v - 0.1) for k, v in sorted(
        parts['seeds'].items(), key=lambda kv: -kv[1] * catalog.crops[kv[0]].hours)}
    for item, amount in parts['buy'].items():
        # two days of it lie ready, the shop is a walk
        lack = int(min(2 * amount - home.stock.get(item, 0), home.basket.get(item, 999)))
        if lack > 0:
            plan.buy[item] = lack
    return plan


def home_rows(building):
    from tasks.home.keywords import HomeBuilding
    return HomeBuilding.find(building).queues or 4


def pick_orders(home):
    """
    The best paid orders first; what an open one still needs is held for it.

    Returns:
        tuple[list, dict[str, int]]: Orders to hand in, key -> amount the open ones hold
    """
    stock = Counter(home.stock)
    held = Counter()
    ready = []
    for order in sorted(home.orders, key=lambda o: -o[2]):
        _, needs, _ = order
        if all(stock[item] - held[item] >= amount for item, amount in needs.items()):
            ready.append(order)
            stock.subtract(needs)
        else:
            held.update(needs)
    return ready, dict(held)


def food_to_lay(home, catalog, plan, hours):
    """
    Args:
        home (HomeStock):
        catalog (Catalog):
        plan (DayPlan):
        hours (float): The table has to last

    Returns:
        dict[str, int]: key -> pieces, the ones that sell for the least a satiety first
    """
    want = min(plan.satiety / 24 * hours, home.table_max) - home.table
    foods = [f for f in catalog.foods if f in plan.feed]
    out = {}
    for item in sorted(foods, key=lambda f: catalog.price.get(f, 0) / catalog.foods[f]):
        if want <= 0:
            break
        pieces = int(min(home.stock.get(item, 0), math.ceil(want / catalog.foods[item])))
        if pieces > 0:
            out[item] = pieces
            want -= pieces * catalog.foods[item]
    return out


@dataclass(frozen=True)
class SaleRule:
    """What may go of a good: on a marked-up day, and on another with the reason, for the log"""
    marked_up: int
    usual: int
    why: str = field(default='', compare=False)


@dataclass
class NextWeek:
    """What the sales of the next week have to take. The measured production decides: the plan of 12-25 said 1.37
    million coins a day and the whole week had sold 1.5 million by Friday"""
    # Coins of the goods that wait for their marked-up day
    waiting: float = 0.
    # Coins a day of the goods that are really made, None if measured for less than MEASURED_LEAST days
    made: 'float | None' = None
    # Days measured
    days: float = 0.

    @property
    def over(self):
        """float: Coins the limit has no room for, 0 while the production is not known"""
        return 0. if self.made is None else max(self.waiting + 7 * self.made - WEEK_SALES, 0.)

    def __str__(self):
        text = f'{self.waiting:.0f} coins of goods wait'
        if self.made is None:
            return f'{text}, production measured for {self.days:.1f} of {MEASURED_LEAST} days: nothing goes early'
        text += (f' + 7 x {self.made:.0f} made a day (measured, {self.days:.1f} days) = '
                 f'{self.waiting + 7 * self.made:.0f} of {WEEK_SALES}: ')
        if not self.over:
            return text + 'it fits, nothing goes early'
        return text + f'{self.over:.0f} too much, that goes at the base price in the last {WEEK_END} h of this week'


def wait_days(chance, sure=WAIT_SURE):
    """
    Args:
        chance (float): Part of the 行情 that marks a good up, the game draws one a day
        sure (float): Chance its day has had by then

    Returns:
        float: Days a good waits for its marked-up day at most, 3 for 4 of 7 行情 and 15 for 1 of 7; 11 and 60 with
            WAIT_LONG
    """
    return math.log(1 - sure) / math.log(1 - min(chance, 0.99)) if chance > 0 else 0.


def wait_sure(patient, days):
    """
    Until the production is measured nobody knows if the next week has room for what waits, and sell_early() lets
    nothing go for it: no good waits longer than usual then, else a week could end with room for it unused.

    Args:
        patient (bool): HomeLoop.SaleWait long
        days (float): Of measured production, see next_week()

    Returns:
        float: For wait_days()
    """
    return WAIT_LONG if patient and days >= MEASURED_LEAST else WAIT_SURE


def sale_rules(home, catalog, plan, held=None, sure=WAIT_SURE):
    """
    A marked-up good goes at once, another waits for its day: a stock costs nothing, 1 to 4 of the 7 行情 mark it up and
    that is worth a third. It goes at the base price once it waited wait_days(), so no stock grows for ever. What
    recipes and the table use is not sold: a rate of theirs takes it. The end of the week is up to sell_early().

    Args:
        home (HomeStock):
        catalog (Catalog):
        plan (DayPlan):
        held (dict[str, int] | None): Of the open orders, see pick_orders(), and of the player's reserves
        sure (float): See wait_sure()

    Returns:
        dict[str, SaleRule]: key -> pieces, without the goods nothing may go of
    """
    held = held or {}
    used = {item for recipe in catalog.recipes.values() for item, _ in recipe.materials}
    outputs = {recipe.output for recipe in catalog.recipes.values()}
    out = {}
    for item, stock in home.stock.items():
        if item not in outputs or item in used or item in plan.feed or not catalog.sold(item):
            continue
        free = int(stock - max(held.get(item, 0), catalog.demand.get(item, 0)))
        if free <= 0:
            continue
        waited, limit = home.waited.get(item, 0), wait_days(catalog.chance.get(item, 0), sure)
        if waited < limit:
            out[item] = SaleRule(free, 0)
        else:
            out[item] = SaleRule(free, free, f'waited {waited:.1f} of {limit:.1f} days' if limit else 'never marked up')
    return out


def goods_made(rows, catalog, begun, handed):
    """
    Args:
        rows (dict[int, list[tuple[str, int]]]): HomeStock.rows
        catalog (Catalog):
        begun (dict[str, int]): Recipe key -> pieces started
        handed (dict[str, int]): Item key -> pieces the orders took

    Returns:
        float: Coins of the goods that came into the stock for the sale: what was started, less what the rows still
            make and what the orders took
    """
    made = defaultdict(float)
    for queue in rows.values():
        for key, amount in queue:
            made[key] -= amount
    goods = defaultdict(float)
    for key, amount in begun.items():
        recipe = catalog.recipes.get(key)
        if recipe is not None and catalog.sold(recipe.output):
            goods[recipe.output] += max(made[key] + amount, 0) * recipe.yields
    return sum(max(amount - handed.get(item, 0), 0) * catalog.best_price(item) for item, amount in goods.items())


def next_week(rules, home, catalog, begun, handed, days):
    """
    Args:
        rules (dict[str, SaleRule]): sale_rules()
        home (HomeStock):
        catalog (Catalog):
        begun (dict[str, int]): As goods_made() takes them, of these `days`
        handed (dict[str, int]):
        days (float): Measured

    Returns:
        NextWeek:
    """
    waiting = sum(rule.marked_up * catalog.best_price(item) for item, rule in rules.items() if not rule.usual)
    if days < MEASURED_LEAST:
        return NextWeek(waiting, None, days)
    # over a whole week the rows were as full when it began: what they made then stands for what they still make now
    rows = home.rows if days < MEASURED_WHOLE else {}
    return NextWeek(waiting, goods_made(rows, catalog, begun, handed) / days, days)


def sell_early(rules, home, catalog, week):
    """
    In the last hours of the week, as far as it has room, what the next one has none for goes at the base price.

    Args:
        rules (dict[str, SaleRule]): sale_rules()
        home (HomeStock):
        catalog (Catalog):
        week (NextWeek):

    Returns:
        dict[str, SaleRule]:
    """
    out, over = dict(rules), week.over
    if home.week_hour < WEEK_HOURS - WEEK_END:
        return out
    room = WEEK_SALES - home.sold
    # the ones that wait the longest first
    for item in sorted((item for item, rule in rules.items() if not rule.usual), key=catalog.chance.get):
        price = catalog.price[item]
        pieces = min(math.ceil(over / catalog.best_price(item)), int(room // price), out[item].marked_up)
        if pieces > 0:
            out[item] = SaleRule(out[item].marked_up, pieces, 'no room in the next week, see LoopNextWeek')
            over -= pieces * catalog.best_price(item)
            room -= pieces * price
    return out


def table_use(catalog, plan, rows, hours):
    """
    Satiety the table loses in the next hours: the average of the day, or what the rows at work and the ones of this
    visit take if that is more. A visit starts half a day of them at once and each station works through its own without
    a pause: on 12-25 the average was 1200 an hour, the rows took 4300, and the table was empty after 70 minutes.

    Args:
        catalog (Catalog):
        plan (DayPlan):
        rows (dict[int, list[tuple[str, int]]]): HomeBuilding id -> (recipe key, pieces), the one at work first
        hours (float):

    Returns:
        float:
    """
    used = BASE_SATIETY * hours * catalog.eats
    for queue in rows.values():
        left = hours * 3600
        for key, amount in queue:
            recipe = catalog.recipes.get(key)
            if recipe is not None:
                made = min(amount, left / recipe.seconds)
                used += made * recipe.satiety
                left -= made * recipe.seconds
    return max(plan.satiety / 24 * hours, used)


def table_hours(home, catalog, plan, rows):
    """
    Returns:
        float: Hours the food on the table lasts with these rows, see table_use(), two days at most
    """
    low, high = 0., 48.
    if table_use(catalog, plan, rows, high) <= home.table:
        return high
    for _ in range(12):
        middle = (low + high) / 2
        if table_use(catalog, plan, rows, middle) <= home.table:
            low = middle
        else:
            high = middle
    return low


def food_to_make(home, catalog, plan, hours):
    """
    The food that lacks for the next hours, whatever the rates say: without it every station slows down. A full table
    is ready to be laid at the least: the food of a visit is there for the next one, and until then the rows it starts
    may eat most of what lies on it.

    Returns:
        dict[str, int]: Recipe key -> pieces, the foods of the plan that give the most for what they sell for
    """
    foods = sorted((f for f in catalog.foods if f in plan.feed),
                   key=lambda f: catalog.price.get(f, 0) / catalog.foods[f])
    want = max(plan.satiety / 24 * hours, home.table_max) - home.table
    want -= sum(home.stock.get(food, 0) * catalog.foods[food] for food in foods)
    out = {}
    for food in foods:
        maker = catalog.maker(food)
        if want <= 0:
            break
        if maker is None:
            continue
        pieces = math.ceil(want / catalog.foods[food] / maker.yields)
        out[maker.key] = pieces
        # the wheat may not do for all of it, the next food fills the rest
        able = min((home.stock.get(item, 0) // n for item, n in maker.materials), default=pieces)
        want -= min(pieces, able) * maker.yields * catalog.foods[food]
    return out


def rows_to_start(home, catalog, plan, credit, lead, first=None):
    """
    The batches of a visit: the food that lacks, the chains of the best paid open orders, then what is the furthest
    behind its rate.

    Args:
        home (HomeStock):
        catalog (Catalog):
        plan (DayPlan):
        credit (dict[str, float]): Recipe key -> pieces it is behind its rate, see owe()
        lead (float): Hours the rows have to last
        first (dict[str, int] | None): Recipe key -> pieces, see food_to_make()

    Returns:
        list[tuple[str, int]]: (recipe key, pieces) in the order to start them
    """
    stock = Counter(home.stock)
    free = dict(home.free)
    queued = Counter()
    for rows in home.rows.values():
        for key, amount in rows:
            queued[key] += amount
    out = []

    def start(key, amount):
        recipe = catalog.recipes[key]
        amount = min([math.ceil(amount), recipe.limit] + [stock[i] // n for i, n in recipe.materials])
        if amount < 1 or free.get(recipe.building, 0) < 1:
            return 0
        free[recipe.building] -= 1
        queued[key] += amount
        for item, n in recipe.materials:
            stock[item] -= n * amount
        out.append((key, int(amount)))
        return amount

    for key, amount in (first or {}).items():
        while (more := amount - queued[key]) > 0 and start(key, more):
            pass
    for _, needs, _ in sorted(home.orders, key=lambda o: -o[2])[:ORDERS_FIRST]:
        # down the chain, at most ore -> ingot -> good -> order
        for _ in range(4):
            deeper = Counter()
            for item, amount in needs.items():
                recipe = catalog.maker(item)
                if recipe is None:
                    continue
                missing = amount - stock[item] - queued[recipe.key] * recipe.yields
                if missing <= 0:
                    continue
                pieces = math.ceil(missing / recipe.yields - 1e-9)
                pieces -= start(recipe.key, pieces)
                for material, n in recipe.materials:
                    deeper[material] += pieces * n
            needs = +deeper
            if not needs:
                break

    begun = Counter()
    late = {key: credit.get(key, 0.) + rate / 24 * lead - queued[key] for key, rate in plan.rate.items()
            if key in catalog.recipes}
    # a material made in the first round is there in the next visit, the rounds are for more rows than one limit
    for _ in range(3):
        for key in sorted(late, key=lambda k: -late[k] / plan.rate[k]):
            behind = late[key] - begun[key]
            if behind >= max(plan.rate[key] / 24, 1):
                begun[key] += start(key, behind)
    return out


def owe(credit, plan, hours, started=()):
    """
    Args:
        credit (dict[str, float]): Recipe key -> pieces it is behind
        plan (DayPlan):
        hours (float): Since the last visit
        started (Iterable[tuple[str, int]]): Batches begun since

    Returns:
        dict[str, float]: The new credit, not more than a day of the rate
    """
    out = {key: min(credit.get(key, 0.) + rate / 24 * hours, rate) for key, rate in plan.rate.items()}
    for key, amount in started:
        if key in out:
            out[key] -= amount
    return out
