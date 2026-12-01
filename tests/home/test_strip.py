from alasio.testing.screenshot import image

from assets.home.farm.asset import SEED_STAR
from assets.home.food.asset import FOOD_STAR
from tasks.home.farm import SEED_STAR_BAND, seed_icons, seed_item, seed_options
from tasks.home.feed import FOOD_STAR_BAND, food_icons, food_options, food_stars
from tasks.home.home import Home
from tasks.home.keywords import HomeFood, HomeSeed
from tasks.item.keywords import Item

WHEAT = HomeSeed.find('普通金麦种子')
WHEAT_2 = HomeSeed.find('优质金麦种子')
RADISH = HomeSeed.find('普通脆心红萝种子')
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

    @image('home/food_fed.webp')
    def test_food_fed(self, main: Home):
        assert main.find_food([BISCUIT]) is None
        # the soft cloud of 雾荧蕈 nearly fits the empty cell after the last stack
        assert main.food_stacks(food_icon(HomeFood.find('雾荧蕈'))) == []
        assert [food for _, food in main.food_stacks(food_icon(APPLE))] == [APPLE]
