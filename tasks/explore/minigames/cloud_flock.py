"""Follow sunlit 浮云 between slow screenshots and aim each tap at where the body will be when it lands."""
import math
from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

# Seconds from a click call to the screenshot that first shows it. 06:57–07:02:
# between .64 and .87 on eight taps. 09:03: the cyan flash was already there
# after .33–.48 on 30 of 43 taps. The delay moves with the host, so each rail
# measures its own and starts from a value between the two.
LANDING = .5
# A star was on the head 1.59s after a scoring tap and absent .64s after it.
_RETRY = 1.9
# 09:03: 130 taps for 27 animals ended at zero. A tap on a counted 浮云 or on
# bare ground costs nothing, one on any other kibo costs a point.
_ATTEMPTS = 2
# Two taps leave about .1s between touches. Faster series have not been tried on the rail.
TAPS_PER_FRAME = 2
# 13:10–13:15: a third of the screenshots came more than 1.6s after the one before.
_LOST = 2.6
# 09:03: 34 of 36 penalised taps landed within 25px of a pale body that showed
# no coiled horn. Keep that far from anything else, further for a fast body
# whose landing is less certain, and further again once points are lost.
_ROOM = 20
GIVE_UP = 3


class Landing:
    """How long this host takes to show a tap: read from the cyan flash a tap leaves, else from its pace."""

    def __init__(self):
        self.pending = deque(maxlen=8)
        self.ages = deque(maxlen=12)
        self.shots = deque(maxlen=7)
        self.idle = None

    def sent(self, when, point):
        self.pending.append([when, point, False])

    def rest(self, when):
        """The caller has finished with this screenshot. The next one is being taken from now on."""
        self.idle = when

    def observe(self, image, now):
        if self.idle is not None and 0 < now - self.idle < 5:
            self.shots.append(now - self.idle)
        for tap in self.pending:
            when, (x, y), seen = tap
            age = now - when
            if seen or not 0 < age <= 1.4:
                continue
            r, g, b = cv2.split(image[max(0, y - 34):y + 34, max(0, x - 34):x + 34])
            flash = (b >= 225) & (g >= 200) & (r <= 200) & (cv2.subtract(b, r) >= 45)
            # The flash is 230–460px of bright cyan. The river is darker and a pale kibo less blue.
            if np.count_nonzero(flash) >= 25:
                tap[2] = True
                self.ages.append(age)

    @property
    def seconds(self):
        if len(self.ages) >= 3:
            # The first screenshot after the landing is up to one interval late.
            return min(1.3, max(.3, sorted(self.ages)[len(self.ages) // 4]))
        if len(self.shots) >= 3:
            # 09:03: screenshots of .33s, landing after .4s. 06:57: .47s and .75s.
            # 13:14: screenshots of 1.0–1.6s and no flash caught on 13 taps; a
            # tap 40px behind its cloud landed on the lamb that followed it.
            return min(1.3, max(.4, sorted(self.shots)[len(self.shots) // 2] + .1))
        return LANDING

    @property
    def spread(self):
        """Seconds by which the landing may differ from `seconds`. Each costs its speed in free ground."""
        return .15 if len(self.ages) >= 3 else .25 * self.seconds


def tap_area(x, y):
    """Inside the pasture, clear of the pause and exit buttons and of both counters."""
    return 45 < x < 1235 and 130 < y < 572 and not (y < 155 and x > 965)


class Ground:
    """How far the pasture itself moved between two screenshots, row by row, whatever the animals did."""

    # 06:57 and 07:01: where neighbours 70px apart moved 60px, the nearest
    # sighting named the wrong animal. The straw, fences and bales give the
    # camera motion without that ambiguity. 07:02: the rows at y=285, 375, 465
    # and 551 moved -16, -29, -50 and -100px together, nearer ground faster.
    _ROWS = ((0, 45), (45, 90), (90, 135), (135, 176))

    def __init__(self):
        self.previous = None
        self.windows = [cv2.createHanningWindow((640, bottom - top), cv2.CV_32F) for top, bottom in self._ROWS]

    def shift(self, image):
        """(a, b, dy): a row at height y moved a + b*y pixels sideways. None when nothing can be compared."""
        gray = cv2.cvtColor(image[240:592], cv2.COLOR_RGB2GRAY)
        small = cv2.resize(gray, (640, 176), interpolation=cv2.INTER_AREA).astype(np.float32)
        previous, self.previous = self.previous, small
        if previous is None:
            return None
        rows = []
        for (top, bottom), window in zip(self._ROWS, self.windows):
            (dx, dy), response = cv2.phaseCorrelate(previous[top:bottom], small[top:bottom], window)
            if response >= .08:
                rows.append((240 + top + bottom, 2. * dx, 2. * dy, response))
        while True:
            if not rows:
                return None
            y, dx, dy, weight = (np.asarray(column) for column in zip(*rows))
            if len(rows) == 1 or np.ptp(y) == 0:
                slope, base = 0., float(dx[0])
            else:
                slope, base = (float(v) for v in np.polyfit(y, dx, 1, w=weight))
            error = np.abs(base + slope * y - dx)
            worst = int(error.argmax())
            # A large animal crossing one row can outweigh the ground there.
            if len(rows) < 3 or error[worst] <= 12 + .2 * abs(dx[worst]):
                return base, slope, float(np.median(dy))
            del rows[worst]


@dataclass
class _Track:
    cloud: tuple
    stamp: float
    drift: tuple[float, float] | None = None
    sightings: int = 1
    coils: int = 0
    steady: bool = False
    fresh: bool = False
    starred: float | None = None
    taps: list = field(default_factory=list)


class SunlitFlock:
    """Every tap needs two sightings of one animal, no star on it and a landing point inside the pasture."""

    def __init__(self):
        self.tracks = []
        self.last = None
        # The camera carries the whole pasture and is steadier than any single
        # body: (stamp, seconds, a, b, dy) of the ground over the latest screenshots.
        self.shifts = deque(maxlen=6)
        # Points seen to disappear from the counter on this rail.
        self.strikes = 0
        # Taps sent by the older search on the same rail: (when, x, y).
        self.others = deque(maxlen=8)

    def _new(self, cloud, now):
        return _Track(cloud, now, coils=int(cloud.coiled), starred=now if cloud.counted else None)

    def reset(self):
        self.tracks = []
        self.last = None
        self.shifts.clear()

    def _carried(self, y, since):
        """Pixels the ground at height y moved after the screenshot taken at `since`."""
        steps = [step for step in self.shifts if step[0] > since]
        return sum(a + b * y for _, _, a, b, _ in steps), sum(step[4] for step in steps)

    def _shift(self, clouds, dt):
        """The displacement shared by most of the animals seen in the previous screenshot."""
        moves = []
        for i, track in enumerate(self.tracks):
            if track.stamp != self.last:
                continue
            for j, cloud in enumerate(clouds):
                dx, dy = cloud.x - track.cloud.x, cloud.y - track.cloud.y
                if (abs(dx) <= 30 + 235 * dt and abs(dy) <= 20 + 60 * dt
                        and max(cloud.size, track.cloud.size) <= 1.5 * min(cloud.size, track.cloud.size)):
                    moves.append((dx, dy, i, j))
        if not moves:
            return None
        # One animal with one candidate is unambiguous. One of several is a guess.
        single = [move[:2] for move in moves if sum(other[2] == move[2] for other in moves) == 1
                  and sum(other[3] == move[3] for other in moves) == 1]
        if len(moves) == 1:
            return (single[0][0], 0., single[0][1]) if single else None
        steps = np.asarray([move[:2] for move in moves], np.float32)
        apart = np.hypot(steps[:, None, 0] - steps[None, :, 0], steps[:, None, 1] - steps[None, :, 1])
        # Near animals cross the screen up to a quarter faster than far ones.
        close = apart <= (16 + .2 * np.hypot(steps[:, 0], steps[:, 1]))[:, None]
        support = close.sum(axis=1).astype(np.float32)
        if self.shifts:
            _, seconds, base, slope, dy = self.shifts[-1]
            expected = np.float32(((base + 400 * slope) / seconds * dt, dy / seconds * dt))
            support -= .004 * np.hypot(*(steps - expected).T)
        best = int(support.argmax())
        if close[best].sum() < 2:
            # Lone animals that walk at their own pace share no displacement.
            if not single:
                return None
            dx, dy = (float(v) for v in np.median(np.asarray(single), axis=0))
            return dx, 0., dy
        dx, dy = (float(v) for v in np.median(steps[close[best]], axis=0))
        return dx, 0., dy

    def _expected(self, track, now):
        """Where the camera and the animal's own pace put it by now."""
        seconds = now - track.stamp
        dx, dy = self._carried(track.cloud.y, track.stamp)
        drift = track.drift or (0., 0.)
        return track.cloud.x + dx + drift[0] * seconds, track.cloud.y + dy + drift[1] * seconds

    def observe(self, clouds, now, ground=None, bodies=()):
        """Update the tracks and return those that may be tapped, most urgent first."""
        dt = None if self.last is None else now - self.last
        shift = None
        if dt is not None and .05 < dt <= _LOST:
            shift = ground if ground is not None else self._shift(clouds, dt)
        if shift is None:
            self.reset()
            self.tracks = [self._new(cloud, now) for cloud in clouds]
            self.last = now
            return []
        self.shifts.append((now, dt, *shift))
        live = [track for track in self.tracks if now - track.stamp <= _LOST]
        options = []
        for track in live:
            seconds = now - track.stamp
            px, py = self._expected(track, now)
            # A walking or flying body crosses about two of its own widths a
            # second. 07:02: one that had stood for a second set off at 60px/s.
            pace = 20 + 1.5 * track.cloud.size if track.drift else 25 + 2.2 * track.cloud.size
            reach = 16 + .15 * math.hypot(px - track.cloud.x, py - track.cloud.y) + pace * min(1.3, seconds)
            for j, cloud in enumerate(clouds):
                if max(cloud.size, track.cloud.size) > 1.75 * min(cloud.size, track.cloud.size):
                    continue
                distance = math.hypot(cloud.x - px, cloud.y - py)
                if distance <= reach and abs(cloud.y - py) <= 16 + (12 + .6 * track.cloud.size) * min(1.3, seconds):
                    options.append((distance, id(track), j, track))
        matched, taken = {}, set()
        for _, key, j, track in sorted(options, key=lambda option: option[:3]):
            if key not in matched and j not in taken:
                matched[key] = track, j
                taken.add(j)
        # A followed animal that hides its horns stays the nearest warm body
        # at the place the camera carried it to. A body never starts a track.
        seen = list(clouds)
        for track in live:
            if id(track) in matched:
                continue
            px, py = self._expected(track, now)
            reach = 10 + .6 * track.cloud.size + 14 * min(1.3, now - track.stamp)
            near = [body for body in bodies
                    if max(body.size, track.cloud.size) <= 1.5 * min(body.size, track.cloud.size)
                    and math.hypot(body.x - px, body.y - py) <= reach
                    and all(body is not other for other in seen)]
            if near:
                matched[id(track)] = track, len(seen)
                seen.append(min(near, key=lambda body: math.hypot(body.x - px, body.y - py)))
        for track in live:
            track.fresh = False
        for track, j in matched.values():
            cloud = seen[j]
            seconds = now - track.stamp
            dx, dy = self._carried(track.cloud.y, track.stamp)
            drift = (cloud.x - track.cloud.x - dx) / seconds, (cloud.y - track.cloud.y - dy) / seconds
            if track.drift is not None:
                drift = tuple(.5 * new + .5 * old for new, old in zip(drift, track.drift))
            # Two animals that join into one outline, or part again, move its centre
            # without moving. So does a head that turns its horn out of sight.
            track.steady = (max(cloud.size, track.cloud.size) <= 1.35 * min(cloud.size, track.cloud.size)
                            and cloud.confidence > 0 and track.cloud.confidence > 0)
            track.cloud, track.stamp, track.drift, track.fresh = cloud, now, drift, True
            track.sightings += 1
            track.coils += cloud.coiled
            if cloud.counted:
                track.starred = now
        self.tracks = live + [self._new(cloud, now) for j, cloud in enumerate(clouds) if j not in taken]
        self.last = now
        ready = [track for track in self.tracks if self._ready(track, now)]
        ready.sort(key=self._time_left)
        return ready

    def flow(self, y):
        """Pixels per second of the ground at height y over at most the last three screenshots."""
        recent = list(self.shifts)[-3:]
        seconds = sum(step[1] for step in recent)
        if not seconds:
            return None
        return sum(a + b * y for _, _, a, b, _ in recent) / seconds, sum(step[4] for step in recent) / seconds

    def velocity(self, track):
        flow = self.flow(track.cloud.y)
        if track.drift is None or flow is None:
            return None
        return flow[0] + track.drift[0], flow[1] + track.drift[1]

    def _ready(self, track, now):
        velocity = self.velocity(track)
        if not track.fresh or not track.steady or velocity is None or math.hypot(*velocity) > 320:
            return False
        # The coiled horn must be in this picture and in an earlier one. 13:14,
        # screenshots 1.2s apart: tapping on the first sighting was tried on
        # the recordings and added five taps, none of them on a cloud.
        if not track.cloud.coiled or track.coils < 2:
            return False
        if track.starred is not None and now - track.starred <= _LOST:
            return False
        # A pace measured over one uncertain interval, or a jump to a neighbour:
        # a small body that outruns the ground needs a third sighting.
        if track.sightings < 3 and math.hypot(*track.drift) > 40 + 1.2 * track.cloud.size:
            return False
        return len(track.taps) < _ATTEMPTS and (not track.taps or now - track.taps[-1] >= _RETRY)

    def _time_left(self, track):
        """Seconds until the body leaves the pasture at its present speed."""
        vx, vy = self.velocity(track)
        for step in range(1, 13):
            if not tap_area(track.cloud.x + .25 * step * vx, track.cloud.y + .25 * step * vy):
                return .25 * step
        return 3.

    def aim(self, track, when, landing, placed=(), spread=.15):
        """The body centre at the moment a click sent at `when` lands, or None when it cannot be reached."""
        vx, vy = self.velocity(track)
        seconds = when - track.stamp + landing
        if not 0 < seconds <= _LOST:
            return None
        # A floating body reverses its vertical drift. Stay within the fleece.
        limit = max(10., .6 * track.cloud.size)
        x, y = round(track.cloud.x + vx * seconds), round(track.cloud.y + max(-limit, min(limit, vy * seconds)))
        if not tap_area(x, y) or any(math.hypot(x - u, y - v) < 36 for u, v in placed):
            return None
        # Whatever stands near it now is where the tap may land if the animal walks on.
        # A landing `spread` seconds off is that far along its path.
        need = _ROOM + spread * math.hypot(vx, vy) + 10 * self.strikes + math.hypot(*track.drift) * seconds
        if track.cloud.room < need:
            return None
        # The other search tapped here a moment ago. Its star needs up to 1.6s to show.
        for sent, u, v in self.others:
            dx, dy = self._carried(v, sent)
            if when - sent <= _RETRY and math.hypot(u + dx - track.cloud.x, v + dy - track.cloud.y) <= 55:
                return None
        return x, y

    @staticmethod
    def tapped(track, when):
        track.taps.append(when)

    def note(self, when, point):
        """A tap this tracker did not send. The animal under it is not tapped again before its star can show."""
        self.others.append((when, *point))
