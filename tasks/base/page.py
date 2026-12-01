import traceback

from module.base.button import get_button


class Page:
    """
    A page of the game and how to leave it.

    Pages form a graph: `page.link(button, destination)` says clicking `button`
    on `page` leads to `destination`. `UI.ui_goto()` walks the graph, so a task
    only names where it wants to be.
    """
    # Key: str, page name like "page_main"
    # Value: Page, page instance
    all_pages = {}

    @classmethod
    def clear_connection(cls):
        for page in cls.all_pages.values():
            page.parent = None

    @classmethod
    def init_connection(cls, destination):
        """
        Initialize an A* path finding among pages.

        Args:
            destination (Page):
        """
        cls.clear_connection()

        visited = [destination]
        visited = set(visited)
        while 1:
            new = visited.copy()
            for page in visited:
                for link in cls.iter_pages():
                    if link in visited:
                        continue
                    if page in link.links:
                        link.parent = page
                        new.add(link)
            if len(new) == len(visited):
                break
            visited = new

    @classmethod
    def iter_pages(cls):
        return cls.all_pages.values()

    @classmethod
    def iter_check_buttons(cls):
        for page in cls.all_pages.values():
            yield page.check_button

    def __init__(self, check_button):
        """
        Args:
            check_button (Asset): An asset that appears on this page only
        """
        self.check_button = check_button
        self.links = {}
        (filename, line_number, function_name, text) = traceback.extract_stack()[-2]
        self.name = text[:text.find('=')].strip()
        self.parent = None
        Page.all_pages[self.name] = self

    def __eq__(self, other):
        return self.name == other.name

    def __hash__(self):
        return hash(self.name)

    def __str__(self):
        return self.name

    __repr__ = __str__

    def link(self, button, destination):
        """
        Args:
            button (Asset): Clicking it on this page goes to `destination`
            destination (Page):
        """
        self.links[destination] = button

    @property
    def check(self):
        return get_button(self.check_button)


"""
Pages of the game.

page_main is the world HUD, every other page is reached from it.
Most full screen pages share the same X at the top right (MENU_CLOSE).
"""
from assets.base.page.asset import MAIN_GOTO_MENU, MENU_CHECK, MENU_CLOSE  # noqa: E402

page_main = Page(MAIN_GOTO_MENU)
page_menu = Page(MENU_CHECK)
page_main.link(MAIN_GOTO_MENU, destination=page_menu)
page_menu.link(MENU_CLOSE, destination=page_main)

"""
Homestead (tasks/home)
"""
from assets.home.cook.asset import BUILDING_BACK, BUILDING_CHECK, BUILDING_GOTO_COOK, COOK_CHECK  # noqa: E402
from assets.home.farm.asset import FARM_CHECK, FARM_GOTO_SEED, SEED_CHECK  # noqa: E402
from assets.home.food.asset import FOOD_CHECK  # noqa: E402
from assets.home.hub.asset import (  # noqa: E402
    HOME_CHECK, HOME_GOTO_BUILDING, HOME_GOTO_FARM, HOME_GOTO_FOOD, HOME_GOTO_ORDER, MENU_GOTO_HOME)
from assets.home.order.asset import ORDER_CHECK  # noqa: E402

# 家园中枢, the hub of the homestead
page_home = Page(HOME_CHECK)
page_menu.link(MENU_GOTO_HOME, destination=page_home)
page_home.link(MENU_CLOSE, destination=page_menu)
# 订单看板
page_home_order = Page(ORDER_CHECK)
page_home.link(HOME_GOTO_ORDER, destination=page_home_order)
page_home_order.link(MENU_CLOSE, destination=page_home)
# 奇波餐桌
page_home_food = Page(FOOD_CHECK)
page_home.link(HOME_GOTO_FOOD, destination=page_home_food)
page_home_food.link(MENU_CLOSE, destination=page_home)
# 耕作小屋 and its 种子仓库
page_home_farm = Page(FARM_CHECK)
page_home.link(HOME_GOTO_FARM, destination=page_home_farm)
page_home_farm.link(MENU_CLOSE, destination=page_home)
page_home_seed = Page(SEED_CHECK)
page_home_farm.link(FARM_GOTO_SEED, destination=page_home_seed)
page_home_seed.link(MENU_CLOSE, destination=page_home_farm)
# 建筑管理 and its 烹饪锅
page_home_building = Page(BUILDING_CHECK)
page_home.link(HOME_GOTO_BUILDING, destination=page_home_building)
page_home_building.link(BUILDING_BACK, destination=page_home)
page_home_cook = Page(COOK_CHECK)
page_home_building.link(BUILDING_GOTO_COOK, destination=page_home_cook)
page_home_cook.link(MENU_CLOSE, destination=page_home_building)
