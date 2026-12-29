"""
Scrollbars of lists (SRC module/ui/scroll.py): where the thumb is tells where the list is.

    ACTIVITY_SCROLL = Scroll((1252, 133, 1258, 541), color=(255, 255, 255), name='ACTIVITY_SCROLL',
                             drag_area=(880, 180, 920, 500))
    ACTIVITY_SCROLL.set_top(main=self)
    while 1:
        ... read the rows on screen ...
        if ACTIVITY_SCROLL.at_bottom(main=self):
            break
        ACTIVITY_SCROLL.next_page(main=self)
"""
import random

import numpy as np

from alasio.base.image.color import color_similarity_2d, rgb2gray
from alasio.base.op.rng import random_rectangle_point
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import get_button
from module.device.control import random_rectangle_vector


class Scroll:
    """
    A scrollbar with a thumb of one colour (SRC module/ui/scroll.py:11).

    Positions go from 0 (the top of the list) to 1 (its bottom). `set()` drags until the thumb is there:
    the thumb itself, or with `drag_area` the list. Most bars of this game are a gauge only, a thin line that
    can not be held: the list is dragged the other way, by as far as the list moves for that distance of the
    thumb (SRC tasks/rogue/event/event.py:122 OptionScroll does the same by overriding position_to_screen()).
    The list is dragged with Control.drag, which holds still before the finger lifts, so it does not fling.

    Attributes:
        reached (bool): If the last set() got where it should. False if the list did not go there
    """
    color_threshold = 221
    drag_threshold = 0.05
    edge_threshold = 0.05
    edge_add = (0.3, 0.5)
    # Drags in a row that bring the list no nearer, then set() ends
    still_limit = 3

    def __init__(self, area, color, is_vertical=True, name='Scroll', drag_area=None):
        """
        Args:
            area (tuple | Asset | Button): The whole track of the bar, (x1, y1, x2, y2)
            color (tuple): RGB of the thumb
            is_vertical (bool): True if vertical, false if horizontal.
            name (str):
            drag_area (tuple): Where to drag the list, for a bar that can not be dragged itself. None to drag the bar
        """
        if isinstance(area, (tuple, list)):
            area = tuple(int(v) for v in area)
        else:
            area = tuple(get_button(area).area)
        self.area = area
        self.color = color
        self.is_vertical = is_vertical
        self.name = name
        self.drag_area = tuple(drag_area) if drag_area is not None else None

        if self.is_vertical:
            self.total = self.area[3] - self.area[1]
        else:
            self.total = self.area[2] - self.area[0]
        # Just default value, will change in match_color()
        self.length = self.total / 2
        self.drag_interval = Timer(1, count=2)
        self.drag_timeout = Timer(5, count=10)
        self.reached = False

    def __str__(self):
        return f'{self.__class__.__name__}({self.name})'

    __repr__ = __str__

    def match_color(self, main):
        """
        Args:
            main (ModuleBase):

        Returns:
            np.ndarray: Shape (n,), dtype bool, True where the thumb is
        """
        image = main.image_crop(self.area, copy=False)
        image = color_similarity_2d(image, color=self.color)
        mask = np.max(image, axis=1 if self.is_vertical else 0) > self.color_threshold
        self.length = int(np.sum(mask))
        return mask

    def cal_position(self, main):
        """
        Args:
            main (ModuleBase):

        Returns:
            float: 0 to 1, 0 if the thumb is not on screen
        """
        mask = self.match_color(main)
        if not self.length:
            logger.attr(self.name, 'no thumb')
            return 0.
        middle = float(np.mean(np.where(mask)[0]))
        if self.total <= self.length:
            # The whole list is in view
            return 0.

        position = (middle - self.length / 2) / (self.total - self.length)
        position = min(max(position, 0.), 1.)
        logger.attr(self.name, f'{position:.2f} ({middle}-{self.length / 2})/({self.total}-{self.length})')
        return position

    def position_to_screen(self, position, random_range=(-0.05, 0.05)):
        """
        Convert scroll position to screen coordinates.
        Call cal_position() or match_color() to get length, before calling this.

        Args:
            position (int, float):
            random_range (tuple):

        Returns:
            tuple[int]: (upper_left_x, upper_left_y, bottom_right_x, bottom_right_y)
        """
        position = np.add(position, random_range)
        middle = position * (self.total - self.length) + self.length / 2
        middle = middle.astype(int)
        if self.is_vertical:
            middle += self.area[1]
            while np.max(middle) >= 720:
                middle -= 2
            while np.min(middle) <= 0:
                middle += 2
            area = (self.area[0], middle[0], self.area[2], middle[1])
        else:
            middle += self.area[0]
            while np.max(middle) >= 1280:
                middle -= 2
            while np.min(middle) <= 0:
                middle += 2
            area = (middle[0], self.area[1], middle[1], self.area[3])
        return area

    def appear(self, main):
        """
        Args:
            main (ModuleBase):

        Returns:
            bool: If the thumb is on screen
        """
        return np.mean(self.match_color(main)) > 0.1

    def is_draggable(self, main):
        """
        If scroll `length` is just a little smaller than `total`,
        game client may not respond to such a short swipe.

        Args:
            main (ModuleBase):

        Returns:
            bool:
        """
        _ = self.cal_position(main)
        return self.length / self.total < 0.95

    def at_top(self, main):
        return self.cal_position(main) < self.edge_threshold

    def at_bottom(self, main):
        return self.cal_position(main) > 1 - self.edge_threshold

    def drag(self, main, current, position, random_range=(-0.05, 0.05), distance_check=True):
        """
        One drag from `current` towards `position`.

        Args:
            main (ModuleBase):
            current (float):
            position (float):
            random_range (tuple):
            distance_check (bool): Whether to drop short swipes of the bar
        """
        if self.drag_area is None:
            p1 = random_rectangle_point(self.position_to_screen(current), n=1)
            p2 = random_rectangle_point(self.position_to_screen(position, random_range=random_range), n=1)
            main.device.swipe(p1, p2, name=self.name, distance_check=distance_check)
            return
        # A gauge: the thumb has to move by (target - current) of its free track, the list total / length times
        # as far and the other way, the finger with the list
        target = position + random.uniform(*random_range)
        distance = (target - current) * (self.total - self.length) * self.total / max(self.length, 1)
        vector = (0, -distance) if self.is_vertical else (-distance, 0)
        p1, p2 = random_rectangle_vector(vector, self.drag_area)
        # Slow: the game drops the begin of a normal drag, up to 180 px of it, so a short one often does nothing. Of 180
        # px a normal drag moved the list by 0 to 155 px, a slow one by 137 to 165 (JP 12-29, 48 of each)
        main.device.drag(p1, p2, name=self.name, slow=True)

    def set(self, position, main, random_range=(-0.05, 0.05), distance_check=True, skip_first_screenshot=True):
        """
        Set scroll to a specific position. A list that comes no nearer in `still_limit` drags stays where it is: see
        `reached` afterwards, and do not ask for the same position again and again.

        Args:
            position (float, int): 0 to 1.
            main (ModuleBase):
            random_range (tuple(int, float)):
            distance_check (bool): Whether to drop short swipes
            skip_first_screenshot:

        Returns:
            int: Drags done
        """
        logger.info(f'{self.name} set to {position}')
        self.drag_interval.clear()
        self.drag_timeout.reset()
        dragged = 0
        # Distance to go before the nearest drag so far, and the drags since that came no nearer
        nearest = None
        still = 0
        # A position between the ends is reached within drag_threshold, an end only at the end
        threshold = self.drag_threshold
        if position <= self.edge_threshold:
            random_range = np.subtract(0, self.edge_add)
            threshold = self.edge_threshold
        if position >= 1 - self.edge_threshold:
            random_range = self.edge_add
            threshold = self.edge_threshold

        self.reached = False
        for _ in main.loop(skip_first=skip_first_screenshot):
            current = self.cal_position(main)
            if abs(position - current) < threshold:
                self.reached = True
                break
            if self.length:
                self.drag_timeout.reset()
            else:
                if self.drag_timeout.reached():
                    logger.warning('Scroll disappeared, assume scroll set')
                    break
                else:
                    continue

            if self.drag_interval.reached():
                # Nearer is by 3% of a page, ~13 px of the activity list, and by a pixel of the thumb at least
                step = max(self.length * 0.03, 1) / max(self.total - self.length, 1)
                distance = abs(position - current)
                if nearest is None or distance < nearest - step:
                    nearest = distance
                    still = 0
                else:
                    still += 1
                if still >= self.still_limit:
                    logger.info(f'{self.name} stays at {current:.2f} after {still} drags, {position} not reached')
                    break
                self.drag(main, current, position, random_range=random_range, distance_check=distance_check)
                self.drag_interval.reset()
                dragged += 1

        if dragged:
            # A long list takes more drags than GameTooManyClickError allows, each of them is progress. Drags without
            # any end after `still_limit` here
            main.device.click_record_remove(self.name)

        return dragged

    def set_top(self, main, random_range=(-0.05, 0.05), skip_first_screenshot=True):
        return self.set(0.00, main=main, random_range=random_range, skip_first_screenshot=skip_first_screenshot)

    def set_bottom(self, main, random_range=(-0.05, 0.05), skip_first_screenshot=True):
        return self.set(1.00, main=main, random_range=random_range, skip_first_screenshot=skip_first_screenshot)

    def drag_page(self, page, main, random_range=(-0.05, 0.05), skip_first_screenshot=True):
        """
        Drag scroll forward or backward.

        Args:
            page (int, float): Relative position to drag. 1.0 means next page, -1.0 means previous page.
            main (ModuleBase):
            random_range (tuple[float]):
            skip_first_screenshot:

        Returns:
            int: Drags done
        """
        if not skip_first_screenshot:
            main.device.screenshot()
        current = self.cal_position(main)
        if self.total <= self.length:
            return 0

        multiply = self.length / (self.total - self.length)
        target = current + page * multiply
        target = round(min(max(target, 0), 1), 3)
        return self.set(target, main=main, random_range=random_range, skip_first_screenshot=True)

    def next_page(self, main, page=0.8, random_range=(-0.01, 0.01), skip_first_screenshot=True):
        return self.drag_page(page, main=main, random_range=random_range, skip_first_screenshot=skip_first_screenshot)

    def prev_page(self, main, page=0.8, random_range=(-0.01, 0.01), skip_first_screenshot=True):
        return self.drag_page(-page, main=main, random_range=random_range, skip_first_screenshot=skip_first_screenshot)


class AdaptiveScroll(Scroll):
    """
    A thumb found by being brighter than the track beside it, for a thumb whose colour depends on what is behind
    it (SRC module/ui/scroll.py:216). SRC finds the peaks with scipy.signal.find_peaks on the flattened crop,
    APC has no scipy: each line across the bar has the thumb if its brightest pixel inside the bar
    - is at least `height` bright,
    - stands `prominence` above the background, the brighter of the darkest pixels left and right of the bar,
    - is `width` pixels wide at half that prominence.
    """

    def __init__(self, area, parameters=None, background=5, is_vertical=True, name='Scroll', drag_area=None):
        """
        Args:
            area (tuple | Asset | Button): The whole track of the bar
            parameters (dict): height, prominence, width, see above
            background (int): Pixels of the background on each side of the bar, at least 1
            is_vertical (bool): True if vertical, false if horizontal.
            name (str):
            drag_area (tuple): See Scroll
        """
        self.parameters = parameters if parameters is not None else {}
        self.background = max(int(background), 1)
        super().__init__(area, color=(255, 255, 255), is_vertical=is_vertical, name=name, drag_area=drag_area)

    def match_color(self, main):
        parameters = {'height': 128, 'prominence': 30, 'width': 2}
        parameters.update(self.parameters)
        pad = self.background
        if self.is_vertical:
            area = (self.area[0] - pad, self.area[1], self.area[2] + pad, self.area[3])
            image = rgb2gray(main.image_crop(area, copy=False))
        else:
            area = (self.area[0], self.area[1] - pad, self.area[2], self.area[3] + pad)
            # One line of pixels across the bar per position along it, as for a vertical bar
            image = rgb2gray(main.image_crop(area, copy=False)).T
        image = image.astype(np.int16)

        bar = image[:, pad:-pad]
        peak = bar.max(axis=1)
        base = np.maximum(image[:, :pad].min(axis=1), image[:, -pad:].min(axis=1))
        width = (bar * 2 >= (peak + base)[:, None]).sum(axis=1)
        mask = (peak >= parameters['height']) \
            & (peak - base >= parameters['prominence']) \
            & (width >= parameters['width'])
        self.length = int(np.sum(mask))
        return mask
