"""
The inventory strips of the homestead: the stacks of the seed warehouse and of the food table.

A stack is a cell with the game's icon of the item (tasks/item/icon.py), the quality as
1 to 5 stars under the icon, none if the item has no qualities, and the count in the dark
bar at the bottom. Items that only differ in quality share their icon, so the icon tells
the kind of a stack and the stars its quality.
"""
from tasks.home.base import HomeUI
from tasks.item.icon import SCALE_HOME_STRIP, ItemIcon, item_find


def icon_family(items):
    """
    Args:
        items (iterable[ItemBase | None]):

    Returns:
        dict[str, ItemIcon]: One icon per picture, game icon path -> ItemIcon
    """
    icons = {}
    for item in items:
        if item is not None and item.icon_file and item.icon not in icons:
            icons[item.icon] = ItemIcon(item)
    return icons


def stack_center(button):
    """
    The game centres the icon in its cell.

    Returns:
        int: x of the middle of the cell of an icon found on screen
    """
    x1, _, x2, _ = button.area
    return (x1 + x2) // 2


class HomeStrip(HomeUI):
    def strip_stacks(self, icon, family, strip):
        """
        Every stack of the kind of `icon` in a strip. A place where another icon
        of the family fits better is a look-alike of another kind, not a stack.

        Args:
            icon (ItemIcon): An icon of `family`
            family (list[ItemIcon]): Every kind the strip can show
            strip (tuple): (x1, y1, x2, y2) of the strip

        Returns:
            list[ClickButton]: The icons of the stacks, from left to right
        """
        image = self.device.image
        stacks = []
        for button in icon.find_all(image, strip, SCALE_HOME_STRIP):
            x = stack_center(button)
            cell = (max(x - 50, strip[0]), strip[1], min(x + 50, strip[2]), strip[3])
            if icon in item_find(image, family, cell, SCALE_HOME_STRIP):
                stacks.append(button)
        return stacks

    def strip_stars(self, star, button, band):
        """
        Args:
            star: The template of one star, SEED_STAR or FOOD_STAR
            button (ClickButton): Icon of a stack
            band (tuple[int, int]): (y1, y2) of the stars in the strip

        Returns:
            int: Stars under the icon, 0 for an item without qualities
        """
        x = stack_center(button)
        return len(self.match_multi(star, search=(x - 48, band[0], x + 48, band[1])))

    @staticmethod
    def stack_area(button, offset):
        """
        Args:
            button (ClickButton): Icon of a stack
            offset (tuple): (x1, y1, x2, y2), x relative to the middle of the cell, y absolute

        Returns:
            tuple: (x1, y1, x2, y2) on the screenshot
        """
        x = stack_center(button)
        return x + offset[0], offset[1], x + offset[2], offset[3]

