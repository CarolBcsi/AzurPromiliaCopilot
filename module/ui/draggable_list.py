"""
Lists moved by dragging them, without a scrollbar to read (SRC module/ui/draggable_list.py).
A list with a scrollbar is a Scroll (module/ui/scroll.py).

    EVENT_TAB_LIST = DragList('EVENT_TAB_LIST', area=(20, 100, 300, 600))
    EVENT_TAB_LIST.drag(self)                              # True if the list moved, False at its end
    tab = EVENT_TAB_LIST.insight(self, find=self.tab_new)  # drags on until find() returns something
    EVENT_TAB_LIST.drag_to_start(self)                     # back to the start of the list
"""
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.base import match_image
from module.base.button import ClickButton, get_button
from module.device.control import random_rectangle_vector

# px, a finger that goes less is a tap for some lists
MOVE_MIN = 40
REVERSE = {'up': 'down', 'down': 'up', 'left': 'right', 'right': 'left'}
# A view is compared cell by cell: a cell counts if it has texture along the way the list moves (a line or a plain
# background looks the same wherever the list is), it is the same if it matches this well
VIEW_CELL = 32
VIEW_CELL_TEXTURE = 8
VIEW_CELL_SIMILARITY = 0.9
# Fewer cells with texture tell nothing, the whole view is compared then
VIEW_CELLS_MIN = 6
# What two views share has to be this long and this similar to tell how far a drag moved the list
VIEW_SHIFT_OVERLAP = 60
VIEW_SHIFT_SIMILARITY = 0.55


def view_same(before, after, vertical=True):
    """
    How much of a list stands where it stood. Pictures that play inside of a list (a building at work, a bubble)
    change a few cells, a list that moved by 2 px changes nearly all of them.

    Args:
        before (np.ndarray): Crop of the list, RGB
        after (np.ndarray): The same crop of another screenshot
        vertical (bool): If the list moves up and down

    Returns:
        float: 0 to 1, share of the cells with texture that are the same
    """
    cells = []
    for image in (before, after):
        # the green channel is luma enough, and cheap
        image = image[..., 1].astype(np.float32)
        rows, columns = image.shape[0] // VIEW_CELL, image.shape[1] // VIEW_CELL
        image = image[:rows * VIEW_CELL, :columns * VIEW_CELL].reshape(rows, VIEW_CELL, columns, VIEW_CELL)
        cells.append(image - image.mean(axis=1 if vertical else 3, keepdims=True))
    a, b = cells
    a2, b2, ab = (np.einsum('ijkl,ijkl->ik', x, y) / VIEW_CELL ** 2 for x, y in ((a, a), (b, b), (a, b)))
    texture = np.maximum(a2, b2) > VIEW_CELL_TEXTURE ** 2
    if np.count_nonzero(texture) < VIEW_CELLS_MIN:
        return 1. if match_image(before, after, similarity=0.95) else 0.
    return float(np.mean(ab[texture] > VIEW_CELL_SIMILARITY * np.sqrt(a2[texture] * b2[texture])))


def view_shift(before, after, limit, vertical=True):
    """
    How far a drag moved a list, from what both views show. Rows of one height look alike: the whole of what the views
    share is compared, at every distance the finger can have moved it.

    Args:
        before (np.ndarray): Crop of the list, RGB
        after (np.ndarray): The same crop after the drag
        limit (int): The most it can have moved in px, negative for a drag back towards the start
        vertical (bool): If the list moves up and down

    Returns:
        int | None: px the list went on, negative if back, None if the views share nothing
    """
    first, second = (before, after) if limit > 0 else (after, before)
    views = []
    for image in (first, second):
        image = image[..., 1] if vertical else image[..., 1].T
        # edges along the way it moves, thinned out across it
        columns = image.shape[1] // 8
        image = image[:, :columns * 8].reshape(image.shape[0], columns, 8).mean(axis=2, dtype=np.float32)
        views.append(np.diff(image, axis=0))
    first, second = views
    length = first.shape[0]
    best, shift = VIEW_SHIFT_SIMILARITY, None
    for distance in range(1, min(abs(limit), length - VIEW_SHIFT_OVERLAP) + 1):
        a, b = first[distance:], second[:length - distance]
        score = np.vdot(a, b) / max(np.sqrt(np.vdot(a, a) * np.vdot(b, b)), 1.)
        if score > best:
            best, shift = score, distance
    if shift is None:
        return None
    return shift if limit > 0 else -shift


class DragList:
    """
    A list of rows, cards or cells that is moved by dragging it (SRC module/ui/draggable_list.py:15 DraggableList).
    SRC's list knows its rows as keywords in their order; this one only sees whether a drag moved the list,
    what is in it is up to the `find` of the caller.

    A drag holds still before the finger lifts (Control.drag), so the list does not fling: it moves as far as the
    finger did. After a drag the list is read once it stands still: once the list does, what plays inside of it goes on.
    """
    # A drag is a random 65 % to 85 % of the height (width) of the list, SRC draggable_list.py:24
    drag_vector = (0.65, 0.85)
    # Two looks with at least this share of cells the same see the list at the same place. Frames of every list of the
    # script, CN and JP: 0.76 and more at one place, minutes apart, 0.6 and less after a drag, 0.26 if moved by 2 px
    same_view = 0.7

    def __init__(self, name, area, direction='down', drag_vector=None, drag_area=None):
        """
        Args:
            name (str):
            area (tuple | Asset | Button): The list on screen, (x1, y1, x2, y2). What is compared before and after a
                drag, and where the finger goes if there is no drag_area
            direction (str): Where the list goes on to: 'down' for the rows below, 'up', 'right' for the cells
                to the right, 'left'
            drag_vector (tuple[float, float]): Length of a drag as a fraction of the height (width) of the list,
                default `DragList.drag_vector`. Shorter to keep the rows of one view in the next
            drag_area (tuple): Where the finger goes, for lists that do not move from anywhere: e.g. between two
                columns of cards, where a drag that starts on a card does not move the list
        """
        if isinstance(area, (tuple, list)):
            area = tuple(int(v) for v in area)
        else:
            area = tuple(get_button(area).area)
        if direction not in REVERSE:
            raise ValueError(f'Unknown direction of {name}: {direction}')
        self.name = name
        self.area = area
        self.button = ClickButton(area, name=name)
        self.direction = direction
        if drag_vector is not None:
            self.drag_vector = drag_vector
        self.drag_area = tuple(drag_area) if drag_area is not None else area
        # Where the view is, in px from where the caller set it to 0 (the start of the list, when its page opens): every
        # drag is measured from then on. None if it is not known, a list whose place nobody asks for is not measured
        self.offset = None

    def __str__(self):
        return f'DragList({self.name})'

    __repr__ = __str__

    def __eq__(self, other):
        return str(self) == str(other)

    def __hash__(self):
        return hash(self.name)

    def drag_points(self, forward=True):
        """
        Args:
            forward (bool): True to show what comes after the view, False what comes before it

        Returns:
            tuple[tuple[int, int], tuple[int, int]]: Start and end of a drag
        """
        vector = np.random.uniform(*self.drag_vector)
        width, height = self.area[2] - self.area[0], self.area[3] - self.area[1]
        direction = self.direction if forward else REVERSE[self.direction]
        # The finger goes the other way than the view: up to see the rows below
        if direction == 'down':
            vector = (0, -vector * height)
        elif direction == 'up':
            vector = (0, vector * height)
        elif direction == 'right':
            vector = (-vector * width, 0)
        else:
            vector = (vector * width, 0)
        return random_rectangle_vector(vector, self.drag_area)

    def drag(self, main, forward=True):
        """
        Drag the list once and wait until it stands still (SRC draggable_list.py:114 drag_page).

        A drag that moved the list leaves the click record: it was no click repeated on a stuck screen,
        and a long list takes more drags than GameTooManyClickError allows. One that did not move stays in it.

        Args:
            main (ModuleBase):
            forward (bool): True to show what comes after the view, False what comes before it

        Returns:
            bool: If the list moved, False at its end
        """
        p1, p2 = self.drag_points(forward)
        return self._drag(main, p1, p2) is not None

    def _drag(self, main, p1, p2):
        """
        Returns:
            int | None: px the list went on, negative if back; 0 if it moved and its place is not known, None if it did
                not move
        """
        before = main.image_crop(self.area)
        name = f'{self.name}_DRAG'
        main.device.drag(p1, p2, name=name)
        self.wait_until_still(main, before)
        after = main.image_crop(self.area)
        if self.is_same_view(before, after):
            logger.attr(self.name, 'not moved')
            return None
        main.device.click_record_remove(name)
        if self.offset is None:
            logger.attr(self.name, 'moved')
            return 0
        vertical = self.direction in ('up', 'down')
        finger = p1[1] - p2[1] if vertical else p1[0] - p2[0]
        if self.direction in ('up', 'left'):
            finger = -finger
        # Up to a third more than the finger: a list may glide a little
        shift = view_shift(before, after, limit=int(finger * 1.3), vertical=vertical)
        if shift is None:
            logger.attr(self.name, 'moved, no telling how far')
            self.offset = None
            return 0
        self.offset += shift
        logger.attr(self.name, f'moved {shift} to {self.offset}')
        return shift

    def move(self, main, distance):
        """
        Move the list by a distance, to go to a place that is known instead of looking for it view by view. `offset`
        has to be known.

        Args:
            main (ModuleBase):
            distance (int): px to go on, negative to go back. About: under MOVE_MIN px there is nothing to do

        Returns:
            bool: If `offset` tells where the list is now: there, or at its end before that. False if a view could not
                be told from the one before
        """
        vertical = self.direction in ('up', 'down')
        length = self.area[3] - self.area[1] if vertical else self.area[2] - self.area[0]
        # Enough of the view stays in view to measure by
        reach = min(int(length * self.drag_vector[1]), length - 2 * VIEW_SHIFT_OVERLAP)
        target = self.offset + distance
        stuck = 0
        while stuck < 2 and self.offset is not None and abs(target - self.offset) >= MOVE_MIN:
            step = int(np.clip(target - self.offset, -reach, reach))
            # The finger goes the other way than the view
            finger = -step if self.direction in ('down', 'right') else step
            moved = self._drag(main, *random_rectangle_vector((0, finger) if vertical else (finger, 0), self.drag_area))
            # Its end, or a drag the game did not take
            stuck = stuck + 1 if moved is None else 0
        return self.offset is not None

    def is_same_view(self, before, after):
        """
        Args:
            before (np.ndarray): Crop of the list
            after (np.ndarray):

        Returns:
            bool: If the list stands at the same place in both
        """
        return view_same(before, after, vertical=self.direction in ('up', 'down')) >= self.same_view

    def wait_until_still(self, main, before=None):
        """
        Take screenshots until the list stands still after a drag. A look takes 0.3 s on the cloud and up to 1 s on a
        busy host, so none is spent that tells nothing.

        A list dragged past its end springs back (the order board, live 2026-12-23: 85 px on in the first look, back in
        the second), so it is still once two looks in a row show the same place, whatever the first one shows.

        Args:
            main (ModuleBase):
            before (np.ndarray): Crop of the list before the drag, default the current screenshot
        """
        if before is None:
            before = main.image_crop(self.area)
        # Nothing moved yet: the picture may lag behind the finger, one look more
        still = Timer(0.2, count=1).start()
        for _ in main.loop(skip_first=False, timeout=Timer(3, count=10)):
            image = main.image_crop(self.area)
            if not self.is_same_view(before, image):
                before = image
                still = Timer(0.2).start()
            elif still.reached():
                break
        else:
            # No list of the script moves that long by itself: a defect to look into, not a wait to live with
            logger.warning(f'{self} did not come to rest')

    def insight(self, main, find, forward=True, skip_first_screenshot=True):
        """
        Drag the list on until `find()` returns something (SRC draggable_list.py:157 insight_row): look, drag,
        wait until it stands still, look again; the list ended once two consecutive drags stop moving it.
        Skips re-running `find()` on an unchanged view when `drag()` returns False.

        Args:
            main (ModuleBase):
            find (callable): Reads the current screenshot, returns what it looks for, or None
            forward (bool): True to go on towards the end of the list, False back towards its start
            skip_first_screenshot (bool):

        Returns:
            What find() returned, None if the list ended without it. The list stays where it was found.
        """
        logger.info(f'Insight {self}, forward={forward}')
        end = Timer(0.5, count=1)
        moved = True
        for _ in main.loop(skip_first=skip_first_screenshot):
            if moved:
                found = find()
                if found is not None:
                    return found
            moved = self.drag(main, forward=forward)
            if moved:
                end.clear()
            elif end.start().reached():
                logger.info(f'{self} ended without a find')
                return None

    def drag_to_start(self, main, skip_first_screenshot=True):
        """
        Drag the list back to its start, the view a page opens with.

        Args:
            main (ModuleBase):
            skip_first_screenshot (bool):
        """
        logger.info(f'{self} drag to start')
        self.insight(main, find=lambda: None, forward=False, skip_first_screenshot=skip_first_screenshot)
        self.offset = 0
