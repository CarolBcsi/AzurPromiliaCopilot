from types import SimpleNamespace

import pytest

from tasks.home import cook as cook_mod
from tasks.home.cook import COOKING_POT_ID as POT, GUIDE_BISCUIT, GUIDE_GOLD_DISHES, KITCHEN_ID as KITCHEN
from tasks.home.home import HomeCook
from tasks.home.panel import PANEL_ROWS


class Kitchen(HomeCook):
    """
    The pot and the kitchen of 家园币攻略模式 without their pictures: rows in use, the bag, the buildings opened. A
    batch takes the biscuits missing, or two dishes as long as the bag has any.
    """

    def __init__(self, stock=0, wheat=4000, dishes=0, busy=None, biscuits=None, pot=True):
        self.config = SimpleNamespace(HomeCook=SimpleNamespace(TargetStock=20))
        # 3672 of satiety for a feed: 147 biscuits for two on an empty table
        self.hub_satiety = (0, 30700)
        self.stock, self.wheat = stock, wheat
        self.dishes = dict.fromkeys(GUIDE_GOLD_DISHES, dishes)
        self.busy = {POT: 0, KITCHEN: 0, **(busy or {})}
        self.biscuits = {POT: 0, KITCHEN: 0, **(biscuits or {})}
        self.pot = pot
        self.opened = []
        self.batches = []

    def feed_target(self):
        return 3672

    def cook_is_absent(self, building_id):
        return building_id == POT and not self.pot

    def cook_open(self, building_id=None):
        if self.cook_is_absent(building_id):
            return False
        self.opened.append(building_id)
        return True

    def panel_collect(self):
        return 0

    def panel_idle_rows(self):
        return PANEL_ROWS - self.busy[self.opened[-1]]

    def panel_finish_times(self):
        return [600] * self.busy[self.opened[-1]]

    def cook_guide_queued_biscuits(self):
        return self.biscuits[self.opened[-1]]

    def cook_guide_batch(self, recipe, target=None):
        if recipe.id == GUIDE_BISCUIT:
            batch = min(100, self.wheat // 4, target - self.stock)
            if batch <= 0:
                self.cook_settled = True
                return 0
            name = 'biscuit'
        else:
            batch = min(2, self.dishes[recipe.id])
            if batch <= 0:
                return 0
            self.dishes[recipe.id] -= batch
            name = recipe.id
        self.busy[self.opened[-1]] += 1
        self.batches.append((self.opened[-1], name, batch))
        return batch


class TestCookGuide:
    @pytest.fixture(autouse=True)
    def account(self, monkeypatch):
        monkeypatch.setattr(cook_mod, 'home_arg', lambda config, group, arg, default=None: True)
        monkeypatch.setattr(cook_mod, 'known_player_level', lambda config, default=0: 60)
        monkeypatch.setattr(cook_mod, 'needs_save', lambda *args: None)

    def test_each_building_once(self):
        # production 12-25: the kitchen was opened to count its biscuits and again for its dishes, 81 s
        main = Kitchen(dishes=2)
        started, finish = main.cook_guide()
        first, second = GUIDE_GOLD_DISHES
        assert main.opened == [KITCHEN, POT]
        assert main.batches == [(KITCHEN, first, 2), (KITCHEN, second, 2), (POT, 'biscuit', 100)]
        assert started == 104 and len(finish) == 3

    @pytest.mark.parametrize('bag', [{'stock': 200}, {'wheat': 3}])
    def test_nothing_to_cook(self, bag):
        # enough in the bag, or no wheat: that is no different in the kitchen
        main = Kitchen(**bag)
        assert main.cook_guide() == (0, [])
        assert main.opened == [KITCHEN, POT]

    def test_queued_in_the_kitchen(self):
        main = Kitchen(biscuits={KITCHEN: 150})
        assert main.cook_guide() == (0, [])
        assert main.opened == [KITCHEN]
        main = Kitchen(biscuits={KITCHEN: 100})
        main.cook_guide()
        assert main.batches == [(POT, 'biscuit', 47)]

    def test_pot_is_full(self):
        # the row that waited for it takes the biscuits
        main = Kitchen(dishes=20, busy={POT: 4})
        main.cook_guide()
        assert main.opened == [KITCHEN, POT, KITCHEN]
        assert [name for _, name, _ in main.batches] == [
            GUIDE_GOLD_DISHES[0], GUIDE_GOLD_DISHES[1], GUIDE_GOLD_DISHES[0], 'biscuit']

    def test_row_not_needed(self):
        # the pot took the biscuits, the dishes go on in turn
        main = Kitchen(dishes=20)
        main.cook_guide()
        assert main.opened == [KITCHEN, POT, KITCHEN]
        assert [name for building, name, _ in main.batches if building == KITCHEN] == list(GUIDE_GOLD_DISHES) * 2

    def test_no_pot(self):
        main = Kitchen(dishes=2, pot=False)
        main.cook_guide()
        assert main.opened == [KITCHEN]
        assert [name for _, name, _ in main.batches] == ['biscuit', *GUIDE_GOLD_DISHES]
