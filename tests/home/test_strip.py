from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.home.farm.asset import SEED_STAR
from assets.home.food.asset import FOOD_STAR
from module.base.button import ClickButton
from module.config.config import Config
from module.ocr.ocr import Digit
from tasks.home import farm as farm_mod
from tasks.home.farm import (
    OCR_SEED_LAST, SEED_CARD_PLUS, SEED_CARD_QUANTITY, SEED_STAR_BAND, SEED_STRIP, seed_icons, seed_item, seed_options)
from tasks.home.feed import (
    FOOD_STAR_BAND, FOOD_STRIP, OCR_FOOD_LAST, food_icons, food_options, food_stars, satiety_boosts, satiety_fits)
from tasks.home.home import Home
from tasks.home.keywords import HomeFood, HomeSeed
from tasks.home.strip import stack_center
from tasks.item.icon import SCALE_HOME_STRIP, item_find_strip
from tasks.item.keywords import Item
from tests.sim import SimDevice

WHEAT = HomeSeed.find('普通金麦种子')
WHEAT_2 = HomeSeed.find('优质金麦种子')
RADISH = HomeSeed.find('普通脆心红萝种子')
PEPPER = HomeSeed.find('普通狼椒种子')
BISCUIT = HomeFood.find('普通小份波波饼')
BISCUIT_2 = HomeFood.find('优质小份波波饼')
MUSHROOM = HomeFood.find('斑红菇')
APPLE = HomeFood.find('红果')


def center(button):
    x1, y1, x2, y2 = button.area
    return (x1 + x2) // 2, (y1 + y2) // 2


def food_icon(food):
    return food_icons()[Item.find(food.id).icon]


class TestOptions:
    def test_seeds(self):
        seeds = seed_options()
        # 10 crops in 5 qualities, 月麻 and 云棉; the fruit trees are no item
        assert len(seeds) == 52
        assert len(seed_icons()) == 12
        assert seeds[0] == WHEAT
        assert '星语果树' not in [s.cn for s in seeds]
        for seed in seeds:
            assert seed_item(seed).icon_file
            # a crop has a seed of each quality, the stars tell them apart
            same = [s for s in seeds if seed_item(s).icon == seed_item(seed).icon]
            assert sorted(s.star for s in same) in ([0], [1, 2, 3, 4, 5])

    def test_foods(self):
        foods = food_options()
        assert len(foods) == 253
        assert BISCUIT in foods
        stars = food_stars()
        assert stars[BISCUIT.id] == 1 and stars[BISCUIT_2.id] == 2
        assert APPLE.id not in stars
        # every food is told apart from the foods of the same picture by its satiety or by its stars
        for food in foods:
            same = [f for f in foods if Item.find(f.id).icon == Item.find(food.id).icon]
            star = stars.get(food.id, 0)
            twins = [f for f in same if f.pet_satiety == food.pet_satiety and stars.get(f.id, 0) == star]
            assert twins == [food]

    def test_satiety_boost(self):
        # 高能量饮食法 raises the labels by 10% (live 2026-12-20: 普通小份波波饼 shows +55 for 50)
        assert 1000 in satiety_boosts()
        assert satiety_fits(BISCUIT.pet_satiety, 50)
        assert satiety_fits(BISCUIT.pet_satiety, 55)
        assert satiety_fits(BISCUIT_2.pet_satiety, 82) and satiety_fits(BISCUIT_2.pet_satiety, 83)
        assert not satiety_fits(BISCUIT.pet_satiety, 75)
        assert not satiety_fits(BISCUIT.pet_satiety, 0)
        # raised or not, a label still tells every food apart from the foods of its picture with the stars
        foods = food_options()
        stars = food_stars()
        for food in foods:
            same = [f for f in foods if Item.find(f.id).icon == Item.find(food.id).icon
                    and stars.get(f.id, 0) == stars.get(food.id, 0)]
            for boost in satiety_boosts():
                raised = food.pet_satiety * (10000 + boost) // 10000
                assert [f for f in same if satiety_fits(f.pet_satiety, raised)] == [food], (food.cn, raised)


class TestSeed:
    @image('home/seed_empty.webp')
    def test_seed_empty(self, main: Home):
        button = main.seed_stack(WHEAT)
        x, y = center(button)
        assert abs(x - 123) < 6 and abs(y - 614) < 8
        assert main.strip_stars(SEED_STAR, button, SEED_STAR_BAND) == 1
        assert main.get_seed_stock(button) == 448
        # the same picture, but one star
        assert main.seed_stack(WHEAT_2) is None
        assert main.seed_stack(RADISH) is None
        assert main.get_seed_card() is None

    @image('home/seed_seven.webp')
    def test_seed_seven(self, main: Home):
        stacks = []
        for seed in seed_options():
            if seed.star > 1:
                continue
            button = main.seed_stack(seed)
            if button is not None:
                stacks.append((center(button)[0] // 130, seed.cn, main.get_seed_stock(button)))
        # the two blue seeds at the end are no seed of the farm
        assert sorted(stacks) == [
            (0, '普通金麦种子', 352), (1, '普通丰盈玉米种子', 100), (2, '普通脆心红萝种子', 100),
            (3, '普通新月薯种子', 100), (4, '普通狼椒种子', 100)]

    @pytest.mark.parametrize('frame', ['seed_seven', 'jp_seed_queue'])
    def test_one_search_for_all(self, frame):
        # the strip searched once for all icons shows what a search for each of them does
        main = Home.__new__(Home)
        main.device = SimDevice()
        main.device.set_image(image_load(f'collection/home/{frame}.webp'))
        icons = list(seed_icons().values())
        each = sorted((stack_center(button), icon.name) for icon in icons
                      for button in main.strip_stacks(icon, icons, SEED_STRIP))
        once = [(stack_center(button), icon.name) for icon, button in item_find_strip(
            main.device.image, icons, SEED_STRIP, SCALE_HOME_STRIP)]
        assert len(once) == len(each) >= 5
        for (x, name), (x_each, name_each) in zip(once, each):
            assert name == name_each and abs(x - x_each) < 4

    @image('home/seed_quantity.webp')
    def test_seed_quantity(self, main: Home):
        assert main.get_seed_card() == WHEAT
        # the gold frame of the selected stack does not hide it
        assert main.seed_stack(WHEAT) is not None

    @image('item/seed_warehouse.webp')
    def test_stars(self, main: Home):
        # one star under every seed, the two blue ones included
        for k in range(6):
            x = 123 + 130 * k
            stars = main.match_multi(SEED_STAR, search=(x - 48, SEED_STAR_BAND[0], x + 48, SEED_STAR_BAND[1]))
            assert len(stars) == 1, k


class TestFood:
    # The capture shows 普通小份波波饼 at +25, the 12-17 update doubled it to +50: the stack is told by its satiety
    # label, so this frame matches no food of the data any more. Needs a new capture.
    @pytest.mark.xfail(reason='capture predates the 12-17 food satiety change', strict=True)
    @image('home/food.webp')
    def test_food(self, main: Home):
        food, button = main.find_food([BISCUIT_2, BISCUIT])
        assert food == BISCUIT
        x, y = center(button)
        assert abs(x - 153) < 6 and abs(y - 609) < 8
        assert main.get_stack_satiety(button) == 25
        assert main.strip_stars(FOOD_STAR, button, FOOD_STAR_BAND) == 1
        # 优质 gives +38
        assert main.find_food([BISCUIT_2]) is None
        stacks = main.food_stacks(food_icon(MUSHROOM))
        assert [food for _, food in stacks] == [MUSHROOM]
        assert main.strip_stars(FOOD_STAR, stacks[0][0], FOOD_STAR_BAND) == 0
        food, button = main.find_food([APPLE, BISCUIT])
        assert food == APPLE
        assert abs(center(button)[0] - 629) < 6

    @image('home/food_boosted_1221.webp')
    def test_food_boosted(self, main: Home):
        # 高能量饮食法 learnt: 普通小份波波饼 shows +55 for 50 (live 2026-12-21, the table was empty 12-19..21)
        stacks = main.food_stacks(food_icon(BISCUIT))
        assert [food for _, food in stacks] == [BISCUIT]
        assert main.get_stack_satiety(stacks[0][0]) == 55
        food, _ = main.find_food([BISCUIT])
        assert food == BISCUIT
        assert main.get_food_satiety() == (22893, 30700)

    @image('home/food_boosted_1221.webp')
    def test_one_search_for_all(self, main: Home):
        # 20 foods of four kinds, one after the other, took 19 s a view of a busy host
        foods = [food for food in food_options() if any(
            kind in food.cn for kind in ('小份波波饼', '新月炖肉', '狼牙月薯', '风拂麦田'))]
        view = main.food_view(foods)
        assert len(foods) == 20 and list(view) == [BISCUIT]
        assert view[BISCUIT].area == main.food_stack(BISCUIT).area
        # every stack in view, the look-alikes told apart
        assert {food.cn for food in main.food_view(food_options())} == {
            '普通小份波波饼', '斑红菇', '汁石', '桃荔子', '苦阳果', '清月果', '红果', '鹰咬豆'}

    @staticmethod
    def strip(monkeypatch, main, forth, back):
        """
        A strip of foods without pictures: the stacks in view after each drag there, and after each drag back.
        """
        from tasks.home import feed as feed_mod
        views, drags = [forth[0]], []

        def drag(strip, forward=True):
            drags.append(forward)
            ahead = (forth[drags.count(True):] if forward else back[drags.count(False) - 1:])[:1]
            views.extend(ahead)
            return bool(ahead)

        monkeypatch.setattr(main, 'strip_drag', drag)
        monkeypatch.setattr(feed_mod.OCR_FOOD_LAST, 'ocr_single_line', lambda img: 12)
        monkeypatch.setattr(main, 'food_view', lambda foods: {f: f.cn for f in foods if f in views[-1]})
        main.food_forget()
        return drags

    @image('home/food.webp')
    def test_back_to_the_best(self, main: Home, monkeypatch):
        # live 12-26 09:04: a drag fell short, three drags from the start did not show what three drags had shown
        drags = self.strip(monkeypatch, main, [[], [BISCUIT], [], [APPLE]], [[APPLE], [], [BISCUIT], []])
        assert main.find_food([BISCUIT, APPLE]) == (BISCUIT, BISCUIT.cn)
        assert drags == [True]
        drags = self.strip(monkeypatch, main, [[], [BISCUIT], [], [APPLE]], [[APPLE], [], [BISCUIT], []])
        assert main.find_food([BISCUIT_2, BISCUIT, APPLE]) == (BISCUIT, BISCUIT.cn)
        # no further back than needed
        assert drags == [True] * 4 + [False] * 3

    @image('home/food.webp')
    def test_seen_and_lost_is_not_none(self, main: Home, monkeypatch):
        drags = self.strip(monkeypatch, main, [[], [BISCUIT], []], [[], []])
        assert main.find_food([BISCUIT_2, BISCUIT]) == (BISCUIT, None)
        # both ways
        assert drags == [True] * 3 + [False] * 3 + [True]
        # another food is better than none
        self.strip(monkeypatch, main, [[APPLE], [BISCUIT], []], [[], [APPLE]])
        assert main.find_food([BISCUIT_2, BISCUIT, APPLE]) == (APPLE, APPLE.cn)
        # no food is noted as used up, and nothing is tapped
        out = []
        main.device.click = out.append
        monkeypatch.setattr(main, 'find_food', lambda foods: (BISCUIT, None))
        monkeypatch.setattr(main, 'on_page', lambda page: True)
        monkeypatch.setattr(main, 'get_food_satiety', lambda: (19662, 30700))
        monkeypatch.setattr(main, 'record_satiety', lambda current, total: None)
        monkeypatch.setattr(main, 'loop', lambda skip_first: iter(range(5)))
        monkeypatch.setattr(main, 'food_out', out.append)
        assert main.feed_table(23025, [BISCUIT]) == 0 and out == []
        # nor if the strip stopped to follow the drags before its end
        monkeypatch.setattr(main, 'find_food', lambda foods: None)
        main.strip_lost = True
        assert main.feed_table(23025, [BISCUIT]) == 0 and out == []
        main.strip_lost = False
        assert main.feed_table(23025, [BISCUIT]) == 0 and out == [[BISCUIT]]

    @image('home/food_fed.webp')
    def test_a_strip_that_does_not_follow(self, main: Home, monkeypatch):
        drags = []
        monkeypatch.setattr(main.device, 'drag', lambda *args, **kwargs: drags.append(kwargs['slow']), raising=False)
        monkeypatch.setattr('tasks.home.feed.OCR_FOOD_LAST', SimpleNamespace(ocr_single_line=lambda _: 12))
        for seen, lost in ((True, False), (False, True)):
            monkeypatch.setattr(main, 'strip_settle', lambda strip, seen=seen: seen)
            assert not main.strip_drag(FOOD_STRIP) and main.strip_lost == lost
            main.food_forget()
            main.food_walk([BISCUIT_2])
            # what may lie behind is looked for again
            assert main.food_whole == seen
        assert drags == [False] * 3 + [True, True] + [False, True, True]

    @image('home/food_fed.webp')
    def test_food_fed(self, main: Home):
        assert main.find_food([BISCUIT]) is None
        # the soft cloud of 雾荧蕈 nearly fits the empty cell after the last stack
        assert main.food_stacks(food_icon(HomeFood.find('雾荧蕈'))) == []
        assert [food for _, food in main.food_stacks(food_icon(APPLE))] == [APPLE]


def card_center(main, offset):
    x1, y1, x2, y2 = main.seed_card_area(offset)
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestCard:
    @image('home/seed_quantity.webp')
    def test_card_over_first_stack(self, main: Home):
        assert main.get_seed_card() == WHEAT
        x, y = card_center(main, SEED_CARD_PLUS)
        assert abs(x - 226) < 6 and abs(y - 465) < 6
        assert Digit(main.seed_card_area(SEED_CARD_QUANTITY)).ocr_single_line(main.device.image) == 1

    @image('home/seed_card_pepper.webp')
    def test_card_over_fifth_stack(self, main: Home):
        # the card is drawn over the stack it is for, 478 px right of where it is over the first stack
        assert main.get_seed_card() == PEPPER
        x, y = card_center(main, SEED_CARD_PLUS)
        assert abs(x - 705) < 6 and abs(y - 465) < 6
        assert Digit(main.seed_card_area(SEED_CARD_QUANTITY)).ocr_single_line(main.device.image) == 1
        assert abs(center(main.seed_stack(PEPPER))[0] - 643) < 6


class SeedStrip(SimDevice):
    """
    The warehouse of an account with 15 stacks of 130.5 px, as in the log of 12-25: seven kinds for the queue, the
    qualities and kinds that stay. The strip takes a moment to come to rest after a drag, dragged beyond its end it
    gives way and comes back. `lost`: the drags that never reach it, by number.
    """
    PLANTED = [f'普通{crop}种子' for crop in ('红茄', '派派', '新月薯', '金麦', '狼椒', '丰盈玉米', '糖心包菜')]
    STACKS = ['普通金麦种子', '优质金麦种子', '卓越金麦种子', '普通丰盈玉米种子', '普通脆心红萝种子',
              '优质脆心红萝种子', '普通新月薯种子', '普通狼椒种子', '普通红茄种子', '月麻种子', '云棉种子',
              '普通糖心包菜种子', '普通水灵瓜种子', '普通金沙南瓜种子', '普通派派种子']
    PITCH = 130.5
    offset = came_from = 0.
    pulled = False
    moved_at = -9

    def __init__(self, clock, lost=()):
        self.lost = set(lost)
        self.frame = image_load('collection/home/seed_queue_empty.webp')
        self.seeds = [HomeSeed.find(cn) for cn in self.STACKS]
        noise = np.random.default_rng(1).integers(0, 255, (len(self.seeds) + 9, 13, 13, 3), np.uint8)
        self.cells = [np.kron(cell, np.ones((10, 10, 1), np.uint8)) for cell in noise]
        super().__init__(clock)

    def shown(self):
        """Where the strip is right now"""
        rest = min((self.clock.now - self.moved_at) / 0.7, 1)
        pull = 60 * (1 - rest) * (1 if self.offset else -1) if self.pulled else 0
        return self.came_from + (self.offset - self.came_from) * rest + pull

    def view(self):
        """Home.seed_view() of this strip, the stacks that are whole"""
        x1, y1, x2, _ = SEED_STRIP
        out = {}
        for place, seed in enumerate(self.seeds):
            x = round(x1 + 65 + place * self.PITCH - self.shown())
            if x1 <= x - 44 and x + 44 <= x2:
                out[seed] = ClickButton((x - 44, y1 + 20, x + 44, y1 + 88), name=seed.cn)
        return out

    def render(self):
        x1, y1, x2, y2 = SEED_STRIP
        image = self.frame.copy()
        shown = round(self.shown())
        place = max(shown // 130, 0)
        strip = np.concatenate(self.cells[place:place + 10], axis=1)
        cut = max(shown, 0) - place * 130
        image[y1:y2, x1:x2] = strip[:, cut:cut + x2 - x1]
        return image

    def on_drag(self, p1, p2):
        if len(self.drags) in self.lost:
            return
        end = max(len(self.seeds) * self.PITCH - (SEED_STRIP[2] - SEED_STRIP[0]), 0.)
        self.came_from = min(self.offset, end)
        self.offset = min(max(self.offset + p1[0] - p2[0], 0.), end)
        self.pulled = self.came_from == self.offset
        self.moved_at = self.clock.now


class TestSeedStrip:
    """家园币攻略模式 puts every kind of the plan into the queue, wherever its stack is in the strip"""

    @staticmethod
    def plant(clock, monkeypatch, lost=(), used_up=False, extra=None, queued=()):
        """
        Args:
            extra (dict[int, int] | None): Crop id -> seeds, of 家园循环模式
            queued (Iterable[str]): Kinds in the queue

        Returns:
            tuple[list[str], int, float]: Kinds in the order they were put into the queue, drags and seconds it took
        """
        main = Home.__new__(Home)
        main.config = Config('template', task='Home')
        main.device = device = SeedStrip(clock, lost)
        monkeypatch.setattr(farm_mod, 'home_coin_guide', lambda config: True)
        monkeypatch.setattr(farm_mod, 'known_player_level', lambda config, default=0: 60)
        monkeypatch.setattr(type(OCR_SEED_LAST), 'ocr_single_line', lambda ocr, image, **kwargs: 110)
        main.farm_restock_daily = lambda level: None
        main.farm_enable_seed_option = lambda *args: None
        main.get_seed_card = lambda: None
        main.seed_queue = lambda: ([(HomeSeed.find(cn), 9) for cn in queued], 12 - len(queued))
        if extra is not None:
            main.farm_extra_crops = lambda: extra
        main.seed_view = device.view
        main.seed_stocks = lambda: {seed: 5 if seed.star > 1 else 110 for seed in device.view()}
        planted, amounts = [], {}
        main.farm_sown = amounts.__setitem__

        def goto(page):
            # the page opens with the strip at its start
            device.offset = device.came_from = 0.

        def card(seed, stack):
            assert abs(stack_center(device.view()[seed]) - stack_center(stack)) < 4, 'the stack moved on'
            return True

        def deposit(seed, amount):
            planted.append(seed.cn)
            if used_up:
                device.seeds.remove(seed)
            return amount

        main.ui_goto, main.seed_card_open, main.seed_type_quantity = goto, card, deposit
        assert main.farm_plant() == sum(amounts.values())
        assert [seed.cn for seed in amounts] == planted
        if extra is None:
            assert set(amounts.values()) <= {100}
        else:
            return amounts
        return planted, len(device.drags), clock.now

    def test_few_drags(self, clock, monkeypatch):
        planted, drags, _ = self.plant(clock, monkeypatch)
        assert planted == SeedStrip.PLANTED
        # 3 to read the strip to its end, 3 more to the stacks: production took 19 on 12-25, and missed two kinds
        assert drags <= 7

    def test_used_up(self, clock, monkeypatch):
        planted, drags, _ = self.plant(clock, monkeypatch, used_up=True)
        assert planted == SeedStrip.PLANTED and drags <= 7

    @pytest.mark.parametrize('lost', [{1}, {2, 3}, {4}, {5, 6}, {4, 5, 6}])
    def test_lost_drags(self, clock, monkeypatch, lost):
        # 16 of 81 drags that moved nothing had not reached the strip: 金麦 and 派派 were not planted on 12-25
        planted, _, _ = self.plant(clock, monkeypatch, lost)
        assert planted == SeedStrip.PLANTED


class TestExtraCrops:
    """家园循环模式 sows what its food takes beside the seven crops of the guide"""
    PUMPKIN, MELON, CARROT = 10, 9, 3

    def test_after_the_guide(self, clock, monkeypatch):
        amounts = TestSeedStrip.plant(clock, monkeypatch, extra={self.PUMPKIN: 32, self.CARROT: 400})
        assert [seed.cn for seed in amounts] == [*SeedStrip.PLANTED, '普通金沙南瓜种子', '普通脆心红萝种子']
        # not all 500 of the warehouse, the kibo sow one slot after the other; SeedReserve is kept
        assert [amounts[HomeSeed.find(cn)] for cn in ('普通金沙南瓜种子', '普通脆心红萝种子')] == [32, 100]

    def test_queue(self, clock, monkeypatch):
        extra = {self.PUMPKIN: 32, self.CARROT: 40}
        # the eight of the guide are there: before, the queue was full with them
        eight = [*SeedStrip.PLANTED, '优质金麦种子']
        assert [seed.cn for seed in TestSeedStrip.plant(clock, monkeypatch, extra=extra, queued=eight)] == [
            '普通金沙南瓜种子', '普通脆心红萝种子']
        # no second slot of a crop that waits, and it takes none of the guide's
        waiting = ['普通金沙南瓜种子', *SeedStrip.PLANTED[1:]]
        assert [seed.cn for seed in TestSeedStrip.plant(clock, monkeypatch, extra=extra, queued=waiting)] == [
            '普通红茄种子', '普通派派种子', '普通脆心红萝种子']

    def test_a_slot_is_left(self, clock, monkeypatch):
        # for the seeds of a harvest
        extra = {self.PUMPKIN: 32, self.CARROT: 40, self.MELON: 5, 12: 7}
        eight = [*SeedStrip.PLANTED, '优质金麦种子']
        assert len(TestSeedStrip.plant(clock, monkeypatch, extra=extra, queued=eight)) == 3

    def test_sown_ones_wait_beside(self, clock, monkeypatch):
        # all the 金沙南瓜 of the day are in the queue: still not one of the guide's eight slots
        waiting = ['普通金沙南瓜种子', *SeedStrip.PLANTED[1:]]
        extra = {self.PUMPKIN: 0, self.CARROT: 40}
        assert [seed.cn for seed in TestSeedStrip.plant(clock, monkeypatch, extra=extra, queued=waiting)] == [
            '普通红茄种子', '普通派派种子', '普通脆心红萝种子']

    def test_no_seeds(self, clock, monkeypatch):
        # the strip is read once for a crop the warehouse has none of, not on every visit of the day
        none = []
        monkeypatch.setattr(Home, 'farm_seedless', lambda main, crops: none.append(set(crops)))
        eight = [*SeedStrip.PLANTED, '优质金麦种子']
        assert TestSeedStrip.plant(clock, monkeypatch, extra={self.PUMPKIN: 3, 99: 7}, queued=eight) and none == [{99}]
        monkeypatch.setattr(Home, 'seed_scan', lambda main: pytest.fail('the queue is full'))
        assert TestSeedStrip.plant(clock, monkeypatch, extra={self.PUMPKIN: 0, 99: 0}, queued=eight) == {}
        # nor for one that waits in the queue already, and takes no second slot
        nine = [*eight, '普通金沙南瓜种子']
        assert TestSeedStrip.plant(clock, monkeypatch, extra={self.PUMPKIN: 9, 99: 0}, queued=nine) == {}

    def test_without_the_loop(self, clock, monkeypatch):
        eight = [*SeedStrip.PLANTED, '优质金麦种子']
        assert TestSeedStrip.plant(clock, monkeypatch, extra={}, queued=eight) == {}


class TestScroll:
    @image('home/seed_empty.webp')
    def test_seed_start(self, main: Home):
        # the 8th slot is empty, every stack is in view
        assert OCR_SEED_LAST.ocr_single_line(main.device.image) == 0

    @image('home/seed_scrolled.webp')
    def test_seed_scrolled(self, main: Home):
        # dragged to the end: the two blue seeds, one of them cut, and empty slots
        for seed in seed_options():
            if seed.star <= 1:
                assert main.seed_stack(seed) is None, seed

    @image('home/food.webp')
    def test_food_start(self, main: Home):
        assert OCR_FOOD_LAST.ocr_single_line(main.device.image) == 0

    @image('home/food_scrolled.webp')
    def test_food_scrolled(self, main: Home):
        # the strip keeps where it was dragged to, off the grid of its start
        button = main.food_stack(APPLE)
        assert abs(center(button)[0] - 434) < 8
        assert main.food_stack(BISCUIT) is None
        # cut by the left end of the strip, a whole view of it is a drag away
        assert main.food_stack(MUSHROOM) is None

    @image('home/food.webp')
    def test_find_food_single_pass_avoids_strip_oscillation(self, main: Home, monkeypatch):
        from tasks.home import feed as feed_mod

        drags = []

        def _fake_drag(strip, forward=True):
            drags.append(forward)
            # 3 forward drags move across views 1..3, 4th hits the end; 3 back drags rewind
            fwd_run = 0
            for d in reversed(drags[:-1]):
                if d == forward:
                    fwd_run += 1
                else:
                    break
            return fwd_run < 3

        monkeypatch.setattr(main, 'strip_drag', _fake_drag)
        monkeypatch.setattr(feed_mod.OCR_FOOD_LAST, 'ocr_single_line', lambda img: 12)
        monkeypatch.setattr(main, 'food_view', lambda foods: {})
        main.food_forget()

        foods = [BISCUIT_2] * 12
        assert main.find_food(foods) is None
        # Single forward pass (4 drags including end-stop), zero back-and-forth oscillation
        assert drags == [True, True, True, True]

