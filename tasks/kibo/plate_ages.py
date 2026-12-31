"""
How long every name plate is there. The word SPECIAL comes up to about 1.5 s after the level and the name of its
plate, which have their full brightness by then (JP 12-28 14:35:03, 12-23 17:31), and it is all that tells a 闪光
one. So a plate says nothing before it is WORD_SECONDS old, and only time tells that.

One rule for everything that strikes or lets the own kibo strike: plates are paired one to one from look to look, one
without a partner is new: one of about its size, and of its name if both were read. With one more plate than before one
of them is always new, wherever it stands. Which one may be mixed up beside each other, so what asks waits for all of
them.
"""
import math
from dataclasses import dataclass

from tasks.kibo.plate import KiboPlate, plate_scale
from tasks.kibo.plate_tracks import LINK_SCALE
from tasks.kibo.shiny import WORD_SECONDS

# A plate is at most so far from where it was on the look before, px at 720p
PAIR_PX = 100.
# Seconds between two looks up to which that is so, and px more for each second after it, up to PAIR_FAR_PX: a slow host
# looks every 1 to 1.5 s. On the farm's films 145 of 149 kibo were at most 100 px off after less than 1 s, and 11 of 13
# after 1 to 1.5 s, the other two up to 159 px. Only for the one plate that is left on both looks once all others have
# their partner, so near ones are paired as before
PAIR_LOOK = .6
PAIR_SPEED = 100.
PAIR_FAR_PX = 200.
# Seconds between two looks for that
PAIR_SECONDS = 3.
# One that a look missed, a leaf or an effect before it, keeps its age if it is back so near and so soon
BACK_PX = 60.
BACK_SECONDS = 1.5


@dataclass
class AgedPlate:
    plate: KiboPlate
    size: float
    # time.time() of the first and of the last look at it
    first: float
    last: float
    # Its name as far as a look before read it
    name: str = ''


class PlateAges:
    def __init__(self):
        # AgedPlate of the look before this one, those of BACK_SECONDS too, and of this one
        self.before, self.rows = [], []
        # Which of `before` are on this look
        self.taken = set()
        self.image, self.shown, self.last = None, 0., 0.
        # If the plates of this look are where the next one can find them
        self.still = True

    @property
    def now(self):
        """
        Returns:
            list[tuple]: Icon, time.time() of the first and of the last look, of each plate of the last look
        """
        for row in self.rows:
            # The name is read after the look, if at all: it is another one than that of its partner
            if row.first < self.shown and _is_other(row.name, row.plate.name or ''):
                row.first, row.name = self.shown, ''
        return [(row.plate.icon, row.first, row.last) for row in self.rows]

    def look(self, image, shown, plates):
        """
        Every plate of a screenshot. Asked again for the same one it takes those that are not known yet.

        Args:
            image (np.ndarray): Screenshot
            shown (float): time.time() of it
            plates (list[KiboPlate]):
        """
        if image is not self.image:
            gone = [row for old, row in enumerate(self.before) if old not in self.taken]
            self.before = [row for row in self.rows + gone if self.still and 0 <= shown - row.last <= PAIR_SECONDS]
            self.rows, self.last = [], self.shown
            self.image, self.shown, self.still = image, shown, True
        known = {row.plate.icon for row in self.rows}
        rows = [AgedPlate(row.plate, row.size, shown, shown) for row in self.rows]
        for plate in plates:
            if plate.icon not in known:
                known.add(plate.icon)
                rows.append(AgedPlate(plate, _size(image, plate), shown, shown))
        self._pair(rows)

    def _pair(self, rows):
        near, far = [], []
        reach = min(PAIR_PX + PAIR_SPEED * max(self.shown - self.last - PAIR_LOOK, 0.), PAIR_FAR_PX)
        for old, row in enumerate(self.before):
            for new, other in enumerate(rows):
                if (max(row.size, other.size) > LINK_SCALE * min(row.size, other.size)
                        or _is_other(row.plate.name or row.name, other.plate.name or '')):
                    continue
                off = math.dist(row.plate.icon, other.plate.icon)
                if row.last < self.last:
                    if off <= BACK_PX and self.shown - row.last <= BACK_SECONDS:
                        near.append((off, old, new))
                elif off <= PAIR_PX:
                    near.append((off, old, new))
                elif off <= reach:
                    far.append((old, new))
        partner = {}
        for _, old, new in sorted(near):
            if new not in partner and old not in partner.values():
                partner[new] = old
        left = [old for old, row in enumerate(self.before) if row.last >= self.last and old not in partner.values()]
        if len(left) == 1 and len(partner) == len(rows) - 1:
            partner.update({new: old for old, new in far if old == left[0] and new not in partner})
        for new, row in enumerate(rows):
            row.first = row.last = self.shown
            if new in partner:
                old = self.before[partner[new]]
                row.first, row.name = old.first, old.plate.name or old.name
        self.rows, self.taken = rows, set(partner.values())

    def moved(self):
        """
        She walked or the view turned: no plate is surely one of those before. What this look shows counts from it, and
        the next one starts anew.
        """
        self.before, self.taken, self.still = [], set(), False
        for row in self.rows:
            row.first = self.shown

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


def _size(image, plate):
    """The icon is looked for in the size of a far plate only: the size is that of the 「Lv.」, as for PlateTracks"""
    return (plate_scale(image, plate) if getattr(image, 'shape', None) else 0.) or plate.scale


def _is_other(name, other):
    """If both names were read and have less than half in common: a single glyph is misread now and then"""
    return (min(len(name), len(other)) >= 2
            and 2 * sum(glyph in other for glyph in name) < max(len(name), len(other)))
