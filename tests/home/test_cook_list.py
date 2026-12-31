"""HomeCook.Recipe is a list since 2026-12-31: every chosen dish up to HomeCook.TargetStock, in the player's order"""
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot_device import ScreenshotDevice

from module.config.config import Config
from tasks.home import cook as mod
from tasks.home.cook import HomeCook, dish_icon
from tasks.home.keywords import HomeCooking
from tasks.home.mill import HomeMill
from tasks.home.needs import needs_load, needs_save

BISCUIT, SOUP, SALAD, STEW, MEAT = (HomeCooking.find(ident) for ident in (1051, 1017, 1020, 1010, 1005))
WHEAT, CARROT, CABBAGE = 400101, 400401, 400601


class Pot(HomeCook):
    """
    The panel of the pot: the bag, four rows, the card of the dish selected. A start takes the materials.

    Args:
        bag (dict[int, int]): Item id of the plain quality -> amount, dishes and materials
        chosen (tuple): HomeCook.Recipe
        busy (list[tuple[HomeCooking, int]]): Rows at work
        unlearned (tuple): Dishes the list of the panel lacks
    """
    need = 3000

    def __init__(self, bag, chosen, busy=(), unlearned=(), locked=(), refuse=()):
        super().__init__(Config('template', task='HomeCook'), device=ScreenshotDevice(None))
        # what the template config does not keep: the settings of the player
        self.settings = {'Recipe': tuple(dish.name for dish in chosen)}
        get = self.config.cross_get
        self.config.cross_get = lambda task, group, arg, default=None: self.settings[arg] if (
            arg in self.settings) else get(task, group, arg, default=default)
        self.hub_satiety = (3000, 30700)
        self.bag, self.busy = bag, list(busy)
        self.unlearned, self.locked, self.refuse = unlearned, locked, refuse
        self.shown, self.quantity, self.cards, self.looks = None, 0, [], 0

    def feed_need(self):
        return self.need

    def cook_open(self, building_id=None):
        return True

    def ui_page_appear(self, page):
        return True

    def panel_collect(self):
        return 0

    def panel_idle_rows(self):
        return 4 - len(self.busy)

    def cook_queued(self, recipes):
        return mod.Counter({dish: sum(n for row, n in self.busy if row is dish) for dish in recipes})

    def cook_listed(self, names):
        self.looks += 1
        return set(names) - {dish.cn for dish in self.unlearned}

    def cook_select(self, name):
        self.shown = HomeCooking.find(name)
        self.cards.append(self.shown)
        return True

    def panel_is_locked(self):
        return self.shown in self.locked

    def panel_card(self, needs):
        return self.bag.get(self.shown.variants[0][2], 0), [
            (self.bag.get(m.items[0], 0), m.amount) for m in self.shown.materials]

    def panel_set_quantity(self, quantity):
        self.quantity = quantity
        return quantity <= mod.cook_batch_limit(self.shown)

    def panel_start(self, retry=True):
        if self.shown in self.refuse:
            return False
        assert len(self.busy) < 4
        self.busy.append((self.shown, self.quantity))
        for m in self.shown.materials:
            self.bag[m.items[0]] -= m.amount * self.quantity
            assert self.bag[m.items[0]] >= 0
        return True


@pytest.fixture
def needs(monkeypatch):
    saved = {}
    monkeypatch.setattr(mod, 'needs_save', lambda config, source, short: saved.update(
        {source: {item: n for (_, item), n in short.items() if n > 0}}))
    monkeypatch.setattr(mod, 'needs_load', lambda config, only: {
        ('common_item', item): n for item, n in saved.get(only, {}).items()})
    return saved


@pytest.fixture
def attrs(monkeypatch):
    out = {}
    monkeypatch.setattr(mod.logger, 'attr', lambda name, value: out.update({name: value}))
    return out


def plenty(*dishes, amount=5000):
    return {m.items[0]: amount for dish in dishes for m in dish.materials}


class TestCook:
    def test_every_dish_in_order(self, needs):
        # the biscuit is for the table: two feeds of 3000, 50 each; the others up to TargetStock
        pot = Pot(plenty(SALAD, BISCUIT, SOUP), (SALAD, BISCUIT, SOUP))
        assert pot.cook() == 20 + 120 + 20
        assert pot.busy == [(SALAD, 20), (BISCUIT, 100), (BISCUIT, 20), (SOUP, 20)]
        assert pot.cook_started == [(SALAD, 20), (BISCUIT, 120), (SOUP, 20)]
        # one look at the list for all of them, one card each
        assert pot.looks == 1 and pot.cards == [SALAD, BISCUIT, SOUP]

    def test_what_is_at_work_counts(self, needs):
        # the task is back when half of the rows are done
        pot = Pot(plenty(SALAD, SOUP), (SALAD, SOUP), busy=[(SALAD, 20)])
        assert pot.cook() == 20 and pot.busy == [(SALAD, 20), (SOUP, 20)]
        assert pot.cook() == 0

    def test_materials_missing(self, needs, attrs):
        milk = SOUP.materials[1].items[0]
        pot = Pot({**plenty(SALAD, SOUP, BISCUIT), milk: 0}, (SOUP, SALAD))
        assert pot.cook() == 20 and pot.busy == [(SALAD, 20)]
        assert attrs['CookSkipped'].startswith('红萝排骨汤: 0 of 20, materials short: 醇厚的奶 0/20')
        # what there is of them is used
        pot = Pot({**plenty(SALAD, SOUP), milk: 7}, (SOUP, SALAD))
        assert pot.cook() == 27 and pot.busy == [(SOUP, 7), (SALAD, 20)]

    def test_not_in_the_list_locked_or_refused(self, needs, attrs):
        pot = Pot(plenty(SALAD, SOUP, MEAT, STEW), (SALAD, SOUP, MEAT, STEW), unlearned=(SALAD,), locked=(SOUP,),
                  refuse=(MEAT,))
        assert pot.cook() == 20 and pot.busy == [(STEW, 20)]
        # no card for a dish that is not there
        assert SALAD not in pot.cards
        skipped = [text.split(': ')[0] for text in attrs['CookSkipped'].split('; ')]
        assert skipped == ['清爽沙拉', '红萝排骨汤', '大块头炭烤肉']
        # nor crops for one the pot does not make
        assert CABBAGE not in needs['cook'] and CARROT not in needs['cook']

    def test_full_rows(self, needs, attrs):
        # one card for what is there of a crop, no more
        pot = Pot(plenty(SALAD, SOUP), (SALAD, SOUP), busy=[(STEW, 1)] * 4)
        assert pot.cook() == 0 and pot.cards == [SALAD] and pot.looks == 0
        assert '红萝排骨汤: no free row' in attrs['CookSkipped']

    def test_nothing_chosen(self, needs):
        # only the food of the table, no more than it needs
        pot = Pot(plenty(BISCUIT, SOUP), ())
        assert pot.cook() == 120 and {dish for dish, _ in pot.busy} == {BISCUIT}
        pot = Pot({**plenty(BISCUIT), BISCUIT.variants[0][2]: 120}, ())
        assert pot.cook() == 0
        pot = Pot(plenty(BISCUIT), ())
        pot.settings['Enable'] = False
        assert pot.cook() == 0 and not pot.cards and needs['cook'] == {}

    def test_the_table_is_covered_once(self, needs):
        # 金麦面包 (34) allowed on the table as well: it fills in for the biscuits there is no wheat for
        bread = HomeCooking.find(1001)
        pot = Pot({**plenty(BISCUIT, bread), WHEAT: 400}, (BISCUIT, bread))
        pot.settings['Foods'] = [f'HomeFood_{item}' for item in (9002901, bread.variants[0][2])]
        pot.need = 3400
        assert pot.dish_targets() == {BISCUIT: 136, bread: 20}
        # 100 biscuits of 50, 1800 of the 6800 are left
        assert pot.cook() == 100 + 53

    def test_one_dish_as_before(self, needs):
        # not allowed on the table, and still made for two feeds: 6000 / 22
        pot = Pot(plenty(SOUP), (SOUP,))
        assert pot.dish_targets() == {SOUP: 273} and pot.cook() == 200
        assert pot.busy == [(SOUP, 50)] * 4 and pot.looks == 0


class TestCrops:
    def test_wheat(self, needs):
        # two targets of what the wheat dishes take, 400 at least
        pot = Pot({WHEAT: 120}, (BISCUIT,))
        pot.need = 2000
        assert pot.cook() == 30
        assert needs['cook'] == {WHEAT: 640}
        pot = Pot({WHEAT: 100}, (BISCUIT,))
        pot.need = 500
        pot.settings['TargetStock'] = 30
        assert pot.cook() == 25 and needs['cook'] == {WHEAT: 400}

    def test_crops_no_flour_is_made_of(self, needs):
        breakfast = HomeCooking.find(1063)
        pot = Pot({WHEAT: 700}, (BISCUIT, breakfast, SALAD, SOUP))
        pot.need = 1000
        pot.cook()
        # biscuits 40 x 4 and breakfast 20 x 2 of wheat, twice; one target of the cabbage and the carrots
        assert needs['cook'] == {CABBAGE: 120, CARROT: 80}
        # 新月薯 of 大块头炭烤肉 is asked for by the mill
        pot = Pot({}, (MEAT,))
        pot.cook()
        assert needs['cook'] == {}

    def test_what_was_not_looked_at_stays(self, needs):
        needs['cook'] = {CARROT: 55}
        pot = Pot(plenty(SALAD), (SALAD, SOUP), busy=[(STEW, 1)] * 4)
        pot.cook()
        assert needs['cook'] == {CARROT: 55}

    def test_farm(self, tmp_path, monkeypatch):
        from alasio.ext.path import PathStr
        from types import SimpleNamespace
        from tasks.home.farm import farm_demand
        monkeypatch.setattr('module.config.config_file.env.PROJECT_ROOT', PathStr(str(tmp_path)))
        (tmp_path / 'config').mkdir()
        pot = Pot({}, (BISCUIT, SOUP))
        config = SimpleNamespace(is_template_config=False, config_name='cook_crops', task='HomeFarm',
                                 cross_get=lambda task, group, arg, default=None: default)
        needs_save(config, 'cook', pot.cook_crops_short({BISCUIT: 80, SOUP: 20}, {WHEAT: 120, CARROT: 0}))
        assert farm_demand(config) == {WHEAT: 520, CARROT: 80}
        assert needs_load(config, only='cook') == {('common_item', WHEAT): 520, ('common_item', CARROT): 80}


class TestMill:
    def test_every_dish(self):
        mill = HomeMill(Config('template', task='HomeMill'), device=ScreenshotDevice(None))
        mill.feed_need, mill.hub_satiety = lambda: 3000, (3000, 30700)
        get, chosen = mill.config.cross_get, ('HomeCooking_1051', 'HomeCooking_1010', 'HomeCooking_1055')
        mill.config.cross_get = lambda task, group, arg, default=None: chosen if arg == 'Recipe' else (
            True if (task, arg) == ('HomeCook', 'Enable') else get(task, group, arg, default=default))
        need = mill.mill_cook_need()
        assert need[WHEAT] == 120 * 4
        flours = {m.items[0]: m.amount * 20 for m in STEW.materials}
        egg = {m.items[0]: m.amount * 20 for m in HomeCooking.find(1055).materials}
        assert {item: need[item] for item in (*flours, *egg)} == {
            item: flours.get(item, 0) + egg.get(item, 0) for item in (*flours, *egg)}


class TestQueue:
    @pytest.fixture
    def main(self):
        # two rows of 6 biscuits, 3 of the first done, two rows free
        return HomeCook(Config('template'), device=ScreenshotDevice(image_load('collection/home/jp_cook_queue.webp')))

    def test_rows(self, main):
        assert main.cook_queued([SOUP, BISCUIT, STEW]) == {BISCUIT: 12}
        assert main.cook_queued([SOUP, STEW]) == {}

    def test_no_dish_is_taken_for_another(self, main):
        # the picture of each dish drawn into the second row, as large as the game does
        import cv2
        frame, dishes = main.device.image.copy(), mod.cook_recipes()
        # those with the closest likeness among the others, 1.5 s each
        for dish in map(HomeCooking.find, (1006, 1016, 1034, 1043, 1045, 1049, 1062)):
            image = frame.copy()
            rgb, alpha = dish_icon(dish).image
            size = tuple(round(v * mod.COOK_QUEUE_ICON_SCALE) for v in dish_icon(dish).source_size)
            alpha = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)[..., None] / 255.
            cell = image[461:461 + size[1], 170:170 + size[0]]
            cell[:] = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA) * alpha + (60, 120, 105) * (1 - alpha)
            main.device.image = image
            assert main.cook_queued(dishes)[dish] == 6


def test_the_loop_books_each_dish():
    from tasks.home.loop.notes import COOKING_POT, HomeLoopNotes

    class Cooked:
        cook_started = ()

        def cook(self):
            self.cook_started = [(SOUP, 20), (BISCUIT, 100)]
            return 120

    class Loop(HomeLoopNotes, Cooked):
        loop_station = None

        def __init__(self):
            self.booked = []

        def loop_batch(self, *args):
            self.booked.append(args)

    loop = Loop()
    assert loop.cook() == 120
    assert loop.booked == [(COOKING_POT, dish.variants[0][1], amount, dish.time)
                           for dish, amount in ((SOUP, 20), (BISCUIT, 100))]
