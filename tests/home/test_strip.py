import pytest
from alasio.testing.screenshot import image

from assets.home.farm.asset import SEED_STAR
from assets.home.food.asset import FOOD_STAR
from module.ocr.ocr import Digit
from tasks.home.farm import (
    OCR_SEED_LAST, SEED_CARD_PLUS, SEED_CARD_QUANTITY, SEED_STAR_BAND, seed_icons, seed_item, seed_options)
from tasks.home.feed import (
    FOOD_STAR_BAND, OCR_FOOD_LAST, food_icons, food_options, food_stars, satiety_boosts, satiety_fits)
from tasks.home.home import Home
from tasks.home.keywords import HomeFood, HomeSeed
from tasks.item.keywords import Item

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
        button = main.find_seed(WHEAT)
        x, y = center(button)
        assert abs(x - 123) < 6 and abs(y - 614) < 8
        assert main.strip_stars(SEED_STAR, button, SEED_STAR_BAND) == 1
        assert main.get_seed_stock(button) == 448
        # the same picture, but one star
        assert main.find_seed(WHEAT_2) is None
        assert main.find_seed(RADISH) is None
        assert main.get_seed_card() is None

    @image('home/seed_seven.webp')
    def test_seed_seven(self, main: Home):
        stacks = []
        for seed in seed_options():
            if seed.star > 1:
                continue
            button = main.find_seed(seed)
            if button is not None:
                stacks.append((center(button)[0] // 130, seed.cn, main.get_seed_stock(button)))
        # the two blue seeds at the end are no seed of the farm
        assert sorted(stacks) == [
            (0, '普通金麦种子', 352), (1, '普通丰盈玉米种子', 100), (2, '普通脆心红萝种子', 100),
            (3, '普通新月薯种子', 100), (4, '普通狼椒种子', 100)]

    @image('home/seed_quantity.webp')
    def test_seed_quantity(self, main: Home):
        assert main.get_seed_card() == WHEAT
        # the gold frame of the selected stack does not hide it
        assert main.find_seed(WHEAT) is not None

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
        monkeypatch.setattr(main, 'food_stack', lambda f: None)
        main.strip_scrolled = False

        foods = [BISCUIT_2] * 12
        assert main.find_food(foods) is None
        # Single forward pass (4 drags including end-stop), zero back-and-forth oscillation
        assert drags == [True, True, True, True]

