"""
The inventory strips of the homestead: the stacks of the seed warehouse and of the food table.

A stack is a cell with the game's icon of the item (tasks/item/icon.py), the quality as
1 to 5 stars under the icon, none if the item has no qualities, and the count in the dark
bar at the bottom. Items that only differ in quality share their icon, so the icon tells
the kind of a stack and the stars its quality.

A strip scrolls sideways, without snapping, and keeps where it was dragged to. It is at
its start when the page opens; it holds more slots than it shows, the slots after the last
stack are empty.
"""
import numpy as np
from alasio.logger import logger

from module.base.button import ClickButton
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
    # Set when a search dragged the strip away from its start
    strip_scrolled = False

    def strip_stacks(self, icon, family, strip):
        """
        Every stack of the kind of `icon` in view. A place where another icon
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

    def strip_stars(self, star, button, band, pitch=0):
        """
        Args:
            star: The template of one star, SEED_STAR or FOOD_STAR
            button (ClickButton): Icon of a stack
            band (tuple[int, int]): (y1, y2) of the stars in the strip
            pitch (float): Distance between two stars. A star hidden under its neighbour is not matched on the JP
                client, the count is then read off the span of the stars found

        Returns:
            int: Stars under the icon, 0 for an item without qualities
        """
        x = stack_center(button)
        found = self.match_multi(star, search=(x - 48, band[0], x + 48, band[1]))
        if pitch and len(found) >= 2:
            left = min(r.area[0] for r in found)
            right = max(r.area[0] for r in found)
            return max(len(found), round((right - left) / pitch) + 1)
        return len(found)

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

    def strip_drag(self, strip, forward=True):
        """
        Drag a strip by six cells. A drag holds before releasing, so the strip does not fling.

        Not a DragList (module/ui/draggable_list.py): every search of the seeds and the food rewinds the strip
        first, and a DragList tells its end after 3 s of drags that do not move it. A strip does not snap, a drag of
        six cells moves it unless it is at its end, so here the first drag that does not move it is the end.

        Args:
            strip (tuple): (x1, y1, x2, y2) of the strip
            forward (bool): True to show the stacks after the visible ones, False to go back to the start

        Returns:
            bool: If the strip moved, False at its end
        """
        x1, y1, x2, y2 = strip
        y = (y1 + y2) // 2
        right, left = (x2 - 150, y), (x1 + 150, y)
        before = self.image_crop(strip)
        if forward:
            self.device.drag(right, left, name='STRIP_FORWARD')
        else:
            self.device.drag(left, right, name='STRIP_BACK')
        self.wait_until_stable(ClickButton(strip, name='STRIP'))
        diff = float(np.abs(before.astype(int) - self.image_crop(strip).astype(int)).mean())
        moved = diff > 5
        logger.attr('StripMoved', f'{moved} (diff {diff:.1f})')
        if moved and hasattr(self.device, 'click_record_remove'):
            # As in DragList.drag(): forty stacks are six drags there and six back
            self.device.click_record_remove('STRIP_FORWARD' if forward else 'STRIP_BACK')
        return moved

    def strip_rewind(self, strip):
        """
        Drag a strip back to its start, after a search dragged it away.
        """
        for _ in range(10):
            if not self.strip_drag(strip, forward=False):
                break
        self.strip_scrolled = False
        if hasattr(self.device, 'click_record_remove'):
            self.device.click_record_remove('STRIP_FORWARD')
            self.device.click_record_remove('STRIP_BACK')

    def strip_search(self, strip, find, last):
        """
        Look for something in a strip, in the view at its start and, when every slot there
        is filled, in the views after it.

        Args:
            strip (tuple): (x1, y1, x2, y2) of the strip
            find (callable): Looks at the current screenshot, returns what it found or None
            last (Digit): Count of the last whole slot of the start view, 0 when the slot is empty

        Returns:
            What find() returned, None if it is in no view. The strip stays at the view it was found in.

        Pages:
            in: the page of the strip, the strip at its start or dragged by an earlier search
        """
        if self.strip_scrolled:
            self.strip_rewind(strip)
        result = find()
        if result is not None:
            return result
        if not last.ocr_single_line(self.device.image):
            # the stacks end before the last slot, every stack is in view
            return None
        for _ in range(10):
            if not self.strip_drag(strip, forward=True):
                break
            self.strip_scrolled = True
            result = find()
            if result is not None:
                return result
        return None
