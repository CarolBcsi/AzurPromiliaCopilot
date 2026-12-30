"""
T17 神圣宝箱: the page 宝箱开锁. A key runs up and down beside a bar, the button stops it, and every bright zone
of the bar has to be met once.

All of it is in the game's data (Config/World/Playable/Item/playable_<id>.asset, the spawner 6021400): how fast the key
runs, where the zones are and how long. By its blueprint (ast_level_puzzle_chest_qte) a failed lock only starts anew, it
costs nothing: the row 调查 comes back. The page has no clock (20098 12-28: 20 s without a press).
"""
import math
import time
from dataclasses import dataclass, field

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.lock.asset import LOCK_CLOSE, LOCK_KEY
from module.base.button import get_button
from tasks.map.world.world import DONE, FAILED, SKIP

# The chest opens by itself with the last zone, 1.7 s after the page is gone 获得 shows what was in it (20098 12-30). No
# row comes for that and the chest is gone then
LOOT = 'loot'
# Challenge: units a second the key runs, and (middle, length) of its zones, in units upwards from the middle of the bar
LOCKS = {
    20096: (800, ((-300, 67), (50, 208), (250, 67))),
    20097: (720, ((-250, 132), (-50, 132), (150, 132))),
    20098: (720, ((-242, 208), (100, 67), (250, 67))),
    20272: (720, ((-242, 67), (-90, 132), (228, 208))),
    20273: (800, ((-250, 67), (-150, 67), (0, 67))),
    20274: (850, ((-242, 67), (-90, 132), (228, 208))),
    62054: (720, ((-242, 67), (-90, 132), (200, 67))),
    62055: (720, ((-200, 67), (-50, 67), (250, 132))),
    62056: (720, ((-250, 208), (0, 67), (150, 208))),
    62057: (720, ((-230, 67), (-130, 67), (-30, 67))),
    62060: (800, ((-250, 67), (-150, 67), (0, 67))),
    62061: (850, ((-242, 67), (-90, 132), (228, 208))),
}
# Units of the bar, and rows of the screen for one: the page is laid out for 1920x1080
LINE, UNIT = 737., 2 / 3
# Seconds more than by its speed for a way up and down: 2.078 and not 2.047 over 13 s of film (20098 12-29)
TURNS = .031
# Pictures of the key for its way at least, at most, and the seconds they cover at least. On the film a forecast of .4
# to 2.2 s was more than 40 ms off in 22 % of all cases with 4 pictures and in 13 % with up to 24
FEW, MANY, COVER = 8, 24, 1.
# Row of the middle of the bar, and the columns of its zones left of the shaft of the key
MIDDLE, BAR = 359., (937, 950)
# The middle of the button
BUTTON = 640, 560
# Rows from the top of the ring of the key to its shaft, and rows beside the shaft where it hides the bar
SHAFT, HIDES = 30, 30
# Rows the pictures of the key may be off its way, half of them
FIT = 12.
# Seconds from a touch to the game, and from the game to the picture, together: .09 on 20098 12-29, by the row where the
# key stood after the hit. A narrow zone is 84 to 93 ms long, one that was missed is tried for with another of these
LATE = (.09, .16, .23, .03, .3)
# What a hit may make of it at most
LEAST, MOST = .05, .3
# Seconds from an order to its touch at least, and after a touch until the page has settled: the key all but stands for
# .8 s after a hit, .3 s of them behind the light of it, then it runs on as before
AHEAD, SETTLED = .12, .9
# Rows the key moves at most between two pictures while it stands: 4 on 20098 12-29, on its way it is 38 and more
STOOD = 12
# How much brighter than the bar all colours of its zones are at least: 73 and more on 20098. The page comes with an
# empty bar first, the key at rest beside it
BRIGHT = 35.
# How far one of the colours of a zone, or of the bar, is from what it was once something became of it. With the key all
# over the bar it was 14 at most for the zones and 1 for the bar (20098 12-28)
MET = 24.
# Seconds after a touch in which the bar has to tell what became of it
TOLD = 2.5
# Seconds without the page of the lock and without the world until it is left: how it opens is not known yet
AWAY = 12.
# Seconds for one opening of the page, and how often it is opened
OPEN, OPENED = 90., 8


def key_row(image):
    """
    Returns:
        float | None: Row of the shaft of the key
    """
    x1, y1, x2, y2 = LOCK_KEY.search
    ring = get_button(LOCK_KEY).templates[0].image
    scores = cv2.matchTemplate(cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY),
                               cv2.cvtColor(ring, cv2.COLOR_RGB2GRAY), cv2.TM_CCOEFF_NORMED)
    _, score, _, (_, top) = cv2.minMaxLoc(scores)
    return float(y1 + top + SHAFT) if score >= LOCK_KEY.similarity else None


def wave(phase):
    """Where the key is, 1 at the top end and -1 at the lower one, after a share of its way up and down"""
    return abs(2. * (np.asarray(phase) % 1.) - 1.) * 2. - 1.


@dataclass
class Key:
    """
    The way of the key by the pictures of it

    Attributes:
        speed: Units a second
        seen: (time of the picture, row)
        start: When it was at the top end once, None before the pictures tell
    """
    speed: float
    seen: list = field(default_factory=list)
    start: float = None

    @property
    def period(self):
        return 2. * LINE / self.speed + TURNS

    def add(self, when, row):
        if self.seen and when <= self.seen[-1][0]:
            return
        self.seen = [*self.seen[1 - MANY:], (when, row)]
        if len(self.seen) < FEW or when - self.seen[0][0] < COVER:
            return
        off, self.start = self._fit(self.speed)
        if off > FIT and len(self.seen) >= 2 * FEW:
            # After a hit it runs on as before (20098 12-29). The data has a second speed, of the end
            speed = min(range(100, 1200, 50), key=lambda v: self._fit(v, .02)[0])
            speed = min(range(speed - 40, speed + 41, 10), key=lambda v: self._fit(v, .01)[0])
            off, self.start = self._fit(speed)
            if off <= FIT:
                logger.info(f'T17: the key runs at {speed} units a second, not at {self.speed}')
                self.speed = speed
        if off > FIT:
            self.start = None

    def _fit(self, speed, step=.005):
        """
        Returns:
            tuple[float, float]: Rows the pictures are off, half of them, and when it was at the top end by them
        """
        times, rows = (np.array(v) for v in zip(*self.seen))
        period = 2. * LINE / speed + TURNS
        starts = times[-1] - np.arange(0., period, step)
        way = MIDDLE - UNIT * LINE / 2. * wave((times[None, :] - starts[:, None]) / period)
        off = np.median(np.abs(way - rows[None, :]), axis=1)
        best = int(off.argmin())
        return float(off[best]), float(starts[best])

    def row(self, when):
        return MIDDLE - UNIT * LINE / 2. * wave((when - self.start) / self.period)

    def times(self, place, begin):
        """The two next times from `begin` on at which it passes a place of the bar, in units upwards from the middle"""
        share = (1. - place / (LINE / 2.)) / 4.
        return sorted(begin + (self.start + s * self.period - begin) % self.period for s in (share, 1. - share))


def zone_rows(zone):
    """Rows of a zone, without its ends"""
    place, size = zone
    return MIDDLE - (place + size / 2.) * UNIT + 4., MIDDLE - (place - size / 2.) * UNIT - 4.


def zone_colour(image, zone, key):
    """
    Returns:
        np.ndarray | None: Its colour where the key does not hide it, None where it hides most of it
    """
    top, bottom = zone_rows(zone)
    rows = [y for y in range(math.ceil(top), int(bottom)) if key is None or abs(y - key) > HIDES]
    if len(rows) < 12:
        return None
    return np.median(image[rows, BAR[0]:BAR[1]].reshape(-1, 3), axis=0)


def bar_rows(image, zones, key):
    """
    Returns:
        np.ndarray: Colour of each row of the bar beside its zones, nan where the key hides it
    """
    rows = np.arange(125, 595)
    colours = np.median(image[rows, BAR[0]:BAR[1]], axis=1)
    if key is not None:
        colours[np.abs(rows - key) <= HIDES] = np.nan
    for top, bottom in (zone_rows(z) for z in zones):
        colours[(top - 12 < rows) & (rows < bottom + 12)] = np.nan
    return colours


def next_late(late):
    """The one of LATE after the nearest to it"""
    near = min(range(len(LATE)), key=lambda n: abs(LATE[n] - late))
    return LATE[(near + 1) % len(LATE)]


class Lock:
    """One opening of the page"""

    def __init__(self, ui, pid, late):
        self.ui, self.pid, self.late = ui, pid, late
        speed, self.zones = LOCKS[pid]
        self.key = Key(speed)
        # Met by the pictures
        self.met = set()
        # Colours of the bar and of a zone that is still to be met, None until the page has come
        self.bar = self.fresh = None
        # Presses for each zone
        self.tries = dict.fromkeys(self.zones, 0)
        # The last touch: (when it reaches the game by the pictures, zone, if the key runs up then), None once judged
        self.touch, self.presses = None, 0
        # A press that met no zone: what the game makes of it was not seen yet
        self.missed = False
        # What the last picture after it said, and the rows of the key until the page settled
        self.said, self.stood = None, []

    def look(self, image, when):
        """
        Args:
            image: Screenshot of the page
            when: time.time() of the picture
        """
        row = key_row(image)
        if self.touch and when < self.touch[0] + SETTLED:
            self.stood.append((round(when - self.touch[0], 2), row))
            return
        colours = {z: zone_colour(image, z, row) for z in self.zones}
        bar = bar_rows(image, self.zones, row)
        seen = [c for c in colours.values() if c is not None]
        if self.fresh is None:
            # The key stands still while the page comes, its pictures would spoil the fit
            dark = np.nanmedian(bar, axis=0)
            if row is not None and len(seen) >= 2 and all((c - dark).min() >= BRIGHT for c in seen):
                self.bar, self.fresh = bar, np.median(seen, axis=0)
            return
        off = {z: c is not None and float(np.abs(c - self.fresh).max()) > MET for z, c in colours.items()}
        if self.touch:
            new = {z for z in self.zones if off[z] and z not in self.met}
            # A touch meets one zone at most, more is an effect, and so is another colour of the bar. The same has to be
            # seen twice
            sure = (len(new) <= 1 and new == self.said and colours[self.touch[1]] is not None
                    and np.nanmedian(np.abs(bar - self.bar)) <= MET)
            self.said = new
            if not sure and when < self.touch[0] + TOLD:
                return
            self._judge(new if sure else set(), colours, sure)
        if row is not None:
            self.key.add(when, row)

    def _judge(self, new, colours, sure):
        (_, zone, up), self.touch, self.said = self.touch, None, None
        logger.info(f'T17 pl={self.pid}: press {self.presses} at row {MIDDLE - zone[0] * UNIT:.0f} on the way '
                    f'{"up" if up else "down"}, the key was at {self.stood}')
        logger.info(f'T17 pl={self.pid}: press {self.presses} at {zone[0]}, {self.late:.2f}s ahead, met '
                    f'{[z[0] for z in new]}{"" if sure else ", not sure"}, the zones are '
                    f'{[None if c is None else [int(v) for v in c] for c in colours.values()]}')
        self.met |= new
        if zone not in new:
            # Met beside it: that tells how much too early or too late. Else another try
            aside = [(z[0] - zone[0]) * (1 if up else -1) / self.key.speed for z in new]
            self.late = min(max(self.late + aside[0], LEAST), MOST) if aside else next_late(self.late)
            self.missed = not new
        elif row := self._stop(zone):
            aside = (MIDDLE - zone[0] * UNIT - row) * (1 if up else -1) / UNIT / self.key.speed
            self.late = min(max(self.late + aside, LEAST), MOST)
        # The key may have stopped, or run on from another place
        self.key = Key(self.key.speed)

    def _stop(self, zone):
        """
        Returns:
            float | None: Row where the key stood after it met this zone, that tells how much too early or late it was.
                Only after the touch: a key that turns at an end of the bar shows a row twice as well
        """
        top, bottom = zone_rows(zone)
        for (since, row), (then, other) in zip(self.stood, self.stood[1:]):
            stands = row and other and since >= 0. and then - since >= .08 and abs(other - row) <= STOOD
            if stands and top - 8 < row < bottom + 8:
                return row
        return None

    def act(self, now):
        """
        Presses for the next zone. The longest comes first: the delay matters least there. After two
        presses at each of them in vain the others have their turn, a zone that was met may look as before.

        Returns:
            bool: If a touch was sent
        """
        left = [z for z in self.zones if z not in self.met]
        if self.fresh is None or self.touch or self.key.start is None or not left:
            return False
        zone = max(left, key=lambda z: (-(self.tries[z] // 2), z[1]))
        when = self.key.times(zone[0], now + AHEAD + self.late)[0]
        self.ui.joystick.tap(BUTTON, delay_ms=round((when - self.late - time.time()) * 1000))
        self.presses += 1
        self.stood = []
        self.tries[zone] += 1
        self.touch = when, zone, bool(self.key.row(when + .01) < self.key.row(when))
        return True


def is_lock_open(ui):
    """
    The X is on many pages, the key on this one alone. The button does not tell: from the first touch on it is drawn
    smaller. The light of a hit hides the key for .3 s
    """
    return bool(ui.appear(LOCK_CLOSE)) and key_row(ui.device.image) is not None


def lock_opens(ui, seconds=5.):
    """If the page comes after the touch on the seal: 1.3 s on 20098 12-28"""
    return any(is_lock_open(ui) for _ in ui.loop(timeout=Timer(seconds, count=5)))


def leave_lock(ui):
    """
    Closes the page by its X. Nothing else is touched, no dialog either.

    Pages:
        in: 宝箱开锁
        out: page_main
    """
    world = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(10., count=5)):
        world = world + 1 if ui.is_in_main() else 0
        if world >= 2:
            return True
        if not world and not ui.appear(POPUP_CONFIRM) and is_lock_open(ui):
            ui.appear_then_click(LOCK_CLOSE, interval=2.)
    logger.warning('T17: the page of the lock did not close')
    return False


def _play(ui, pid, late):
    """
    Returns:
        Lock | None: What was done until the page went away, or was left after a miss, else None
    """
    lock, world, away = Lock(ui, pid, late), 0, None
    ui.device.screenshot_interval_set(.1)
    try:
        for _ in ui.loop(skip_first=False, timeout=OPEN):
            if not is_lock_open(ui) or ui.appear(POPUP_CONFIRM):
                if lock.presses and ui.appear(GET_REWARD):
                    return lock
                away = away or time.time()
                world = world + 1 if ui.is_in_main() else 0
                if world >= 2:
                    logger.info(f'T17 pl={pid}: the page is gone after {lock.presses} presses, {len(lock.met)} of '
                                f'{len(lock.zones)} zones seen met')
                    return lock
                if time.time() - away >= AWAY:
                    break
                continue
            world, away = 0, None
            ui.device.stuck_record_clear()
            lock.look(ui.device.image, getattr(ui.device, 'frame_time', None) or time.time())
            if lock.missed:
                # What the zones and the key do then is not known, the seal can be touched anew
                return lock if leave_lock(ui) else None
            lock.act(time.time())
    finally:
        ui.device.screenshot_interval_set()
    logger.warning(f'T17 pl={pid}: {len(lock.met)} of {len(lock.zones)} zones after {lock.presses} presses, leaving')
    leave_lock(ui)
    return None


def _row_again(ui):
    """
    What comes after the page.

    Returns:
        str | tuple | None: LOOT if the chest opened, the row of the seal if that can be touched once more (by the
            blueprint only after a lock that failed), None if there is neither
    """
    from tasks.explore.minigames.runner import find_safe_interact_row

    last = False
    for _ in ui.loop(skip_first=False, timeout=Timer(10., count=6)):
        if ui.appear(GET_REWARD):
            return LOOT
        if ui.appear(POPUP_CONFIRM) or ui.field_special_kibo() is not None:
            return None
        row = find_safe_interact_row(ui.device.image, keywords=('调查',)) if ui.is_in_main() else None
        if row and row[0] == '调查' and last:
            return row[1]
        last = bool(row and row[0] == '调查')
    return None


def _take_loot(ui):
    """
    Closes 获得, what the chest gave shows there. It is hers already, whether the page closes or not

    Pages:
        in: GET_REWARD
        out: page_main
    """
    world = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(10., count=5)):
        world = world + 1 if ui.is_in_main() else 0
        if world >= 2:
            return
        if not world:
            ui.appear_then_click(GET_REWARD, interval=2.)
    logger.warning('T17: the page 获得 did not close')


def pick_lock(ui, spec):
    """
    Pages:
        in: 宝箱开锁
        out: page_main

    Returns:
        str: LOOT when the chest opened with the lock and gave what is in it. DONE when the page is gone and the seal
            with it, without that. FAILED, SKIP for one without data
    """
    if spec.id not in LOCKS:
        logger.warning(f'T17 pl={spec.id}: a lock without data')
        leave_lock(ui)
        return SKIP
    late, presses = LATE[0], 0
    for n in range(OPENED):
        lock = _play(ui, spec.id, late)
        if lock is None:
            return FAILED
        presses += lock.presses
        row = _row_again(ui)
        if row == LOOT and not presses:
            logger.warning(f'T17 pl={spec.id}: 获得 without a press of the lock, not of this chest')
            _take_loot(ui)
            return FAILED
        if row == LOOT:
            logger.info(f'T17 pl={spec.id}: the chest is open')
            _take_loot(ui)
            return LOOT
        if row is None:
            if not ui.is_in_main():
                leave_lock(ui)
                return FAILED
            return FAILED if lock.missed else DONE
        # The page closed on the last touch before its zone was looked at
        late = next_late(lock.late) if lock.touch else lock.late
        logger.info(f'T17 pl={spec.id}: lock {n + 1} did not open, the seal is there again')
        if n + 1 < OPENED:
            ui.device.click(row)
            if not lock_opens(ui):
                break
    return FAILED
