"""
How long every name plate is there. The word SPECIAL comes up to about 1.5 s after the level and the name of its
plate, which have their full brightness by then (JP 12-28 14:35:03, 12-23 17:31), and it is all that tells a 闪光
one. So a plate says nothing before it is WORD_SECONDS old, and only time tells that.

One rule for everything that strikes or lets the own kibo strike: plates are paired one to one from look to look, one
without a partner is new. With one more plate than before one of them is always new, wherever it stands. Which one may
be mixed up beside each other, so what asks waits for all of them.
"""
import math

from tasks.kibo.shiny import WORD_SECONDS

# A plate is at most so far from where it was on the look before, px at 720p
PAIR_PX = 100.
# Seconds between two looks for that
PAIR_SECONDS = 3.
# One that a look missed, a leaf or an effect before it, keeps its age if it is back so near and so soon
BACK_PX = 60.
BACK_SECONDS = 1.5


class PlateAges:
    def __init__(self):
        # [icon, first, last] of the plates before this look, and of those on it
        self.before, self.now = [], []
        # Which of `before` are on this look
        self.taken = set()
        self.image, self.shown, self.last = None, 0., 0.

    def look(self, image, shown, plates):
        """
        Every plate of a screenshot. Asked again for the same one it takes those that are not known yet.

        Args:
            image (np.ndarray): Screenshot
            shown (float): time.time() of it
            plates (list[KiboPlate]):
        """
        icons = [plate.icon for plate in plates]
        if image is not self.image:
            gone = [row for old, row in enumerate(self.before) if old not in self.taken]
            self.before = [row for row in self.now + gone if 0 <= shown - row[2] <= PAIR_SECONDS]
            self.now, self.last = [], self.shown
            self.image, self.shown = image, shown
        icons = list(dict.fromkeys([row[0] for row in self.now] + icons))
        self.now = self._pair(icons)

    def _pair(self, icons):
        pairs = sorted((math.dist(row[0], icon), old, new) for old, row in enumerate(self.before)
                       for new, icon in enumerate(icons))
        first, taken = {}, set()
        for off, old, new in pairs:
            _, since, last = self.before[old]
            near = off <= PAIR_PX if last >= self.last else off <= BACK_PX and self.shown - last <= BACK_SECONDS
            if near and new not in first and old not in taken:
                first[new] = since
                taken.add(old)
        self.taken = taken
        return [[icon, first.get(new, self.shown), self.shown] for new, icon in enumerate(icons)]

    def moved(self):
        """She walked or the view turned: no plate is surely one of those before"""
        self.before, self.now, self.taken, self.image = [], [], set(), None

    def age(self, plate):
        """
        Returns:
            float: Seconds since the first look at this plate, 0. for one that is not on the last look
        """
        return next((self.shown - first for icon, first, _ in self.now if icon == plate.icon), 0.)

    def rest(self, seconds=WORD_SECONDS):
        """
        Returns:
            float: Seconds until every plate of the last look is old enough, 0. if they are or there is none
        """
        return max([0., *(seconds - (self.shown - first) for _, first, _ in self.now)])

    def newest(self):
        """
        Returns:
            float: time.time() of the first look at the newest plate of the last look, 0. without one
        """
        return max((first for _, first, _ in self.now), default=0.)

    def is_young(self):
        """
        Returns:
            bool: If a plate of the last look may be one of a special kibo whose word is not there yet
        """
        return self.rest() > 0
