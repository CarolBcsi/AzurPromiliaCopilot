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
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.base import match_image
from tasks.home.base import HomeUI
from tasks.item.icon import SCALE_HOME_STRIP, ItemIcon, item_find, item_find_strip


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
    # If the last drag was not followed: then a search that ended there has not seen the whole strip
    strip_lost = False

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

    def strip_view(self, icons, family, strip):
        """
        strip_stacks() of a few kinds in one search. For pictures wider than the 40 px item_find_strip() takes for one
        place: a narrow one could stand beside a stack of another kind.

        Args:
            icons (list[ItemIcon]): Icons of `family`
            family (list[ItemIcon]): Every kind the strip can show
            strip (tuple): (x1, y1, x2, y2) of the strip

        Returns:
            dict[ItemIcon, list[ClickButton]]: The stacks of each kind in view, from left to right
        """
        image = self.device.image
        view = {}
        for icon, button in item_find_strip(image, icons, strip, SCALE_HOME_STRIP):
            x = stack_center(button)
            cell = (max(x - 50, strip[0]), strip[1], min(x + 50, strip[2]), strip[3])
            # the look-alikes: all of the family at half size, the best two of them closely
            if any(found is icon for found, _ in item_find_strip(image, family, cell, SCALE_HOME_STRIP)):
                view.setdefault(icon, []).append(button)
        return view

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

    def strip_settle(self, strip, timeout=5):
        """
        Wait until the strip stands still after a drag.

        Returns:
            bool: If it was seen in motion
        """
        image = self.image_crop(strip)
        moving = False
        # The picture of a cloud game may come late, longer than a strip in motion looks the same
        rest, still = Timer(0.3, count=1).start(), Timer(0.8, count=3).start()
        for _ in self.loop(timeout=timeout, skip_first=False):
            now = self.image_crop(strip)
            if not match_image(now, image):
                image, moving = now, True
                rest.reset()
                continue
            if (rest if moving else still).reached():
                break
        else:
            logger.warning('The strip does not come to rest')
        return moving

    def strip_drag(self, strip, forward=True):
        """
        Drag a strip by six cells. A drag holds before releasing, so the strip does not fling.

        One of five drags that left the strip where it was had never reached it (16 of 81 in the logs of 12-21 to
        12-25): the picture did not change for a moment, while a strip dragged beyond its end gives way and comes
        back, which takes a second. Such a drag is repeated, slower, else its place would be taken for the end and the
        stacks behind it for missing.

        Not a DragList (module/ui/draggable_list.py): a DragList tells its end after 3 s of drags that do not move it.
        A strip does not snap, a drag of six cells moves it unless it is at its end.

        Args:
            strip (tuple): (x1, y1, x2, y2) of the strip
            forward (bool): True to show the stacks after the visible ones, False to go back to the start

        Returns:
            bool: If the strip moved, False at its end
        """
        x1, y1, x2, y2 = strip
        y = (y1 + y2) // 2
        right, left = (x2 - 150, y), (x1 + 150, y)
        start, end, name = (right, left, 'STRIP_FORWARD') if forward else (left, right, 'STRIP_BACK')
        before = self.image_crop(strip)
        self.strip_lost = False
        for slow in (False, True, True):
            self.device.drag(start, end, name=name, slow=slow)
            seen = self.strip_settle(strip)
            diff = float(np.abs(before.astype(int) - self.image_crop(strip).astype(int)).mean())
            moved = diff > 5
            logger.attr('StripMoved', f'{moved} (diff {diff:.1f}{"" if seen else ", nothing seen"})')
            if moved and hasattr(self.device, 'click_record_remove'):
                # As in DragList.drag(): forty stacks are six drags there and six back
                self.device.click_record_remove(name)
            if moved or seen:
                return moved
        logger.warning('The strip does not follow the drags')
        self.strip_lost = True
        return False

    def strip_rewind(self, strip):
        """
        Drag a strip back to its start, after a search dragged it away.
        """
        for _ in range(10):
            if not self.strip_drag(strip, forward=False):
                break
        self.strip_scrolled = self.strip_lost
        if hasattr(self.device, 'click_record_remove'):
            self.device.click_record_remove('STRIP_FORWARD')
            self.device.click_record_remove('STRIP_BACK')

    def strip_seek(self, strip, view, wanted, order):
        """
        Bring a stack into view, by the shorter way. Where the strip stands is read off the stacks in view each time
        and never counted: a drag can get lost, and a stack that is used up moves the ones after it.

        Args:
            strip (tuple): (x1, y1, x2, y2) of the strip
            view (callable): () -> dict, the stacks in view -> their buttons
            wanted: The stack to look for, a key of view()
            order (list): The stacks of the strip from left to right, as they were seen before

        Returns:
            ClickButton | None: The stack, None if it is not where it should be
        """
        for _ in range(8):
            stacks = view()
            if wanted in stacks:
                return stacks[wanted]
            seen = [order.index(stack) for stack in stacks if stack in order]
            if wanted not in order or not seen or min(seen) < order.index(wanted) < max(seen):
                break
            if not self.strip_drag(strip, forward=order.index(wanted) > max(seen)):
                break
        return None
