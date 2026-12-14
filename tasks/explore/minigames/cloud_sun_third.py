"""PL20403 in daylight, second and third wave: the horn search with each star on one cloud and the head's own pace."""
import math
import time

import cv2

from module.base.lang import game_lang
from tasks.explore.minigames.cloud_flock import _ROOM, GIVE_UP, TAPS_PER_FRAME, Ground, Landing, SunlitFlock, tap_area
from tasks.explore.minigames.cloud_sunlit import _BOTTOM, _TOP, ROOM, _starred, _stars, sunlit_field, sunlit_flock


def _hosts(star, animal):
    """The star floats over this animal's head: inside the daylight range, above the head and not far beside it."""
    sx, sy, _, _ = star
    x, y, w, h = animal.box
    # 23:35, the one counted cloud of three that walked together, 18 views: its
    # star stood 32–56px above the head point, .5–.9 of the body's half height,
    # and 20–71px beside it, at most 1.5. The cloud next to it was taken for
    # counted while that star was 2.2–3 of its own half heights away, and the
    # top of a hay bale between two heads lay 7–25px below them.
    return (_starred([(sx, sy - _TOP, star[2], star[3])], (x, y - _TOP, w, h))
            and sy <= animal.y - .3 * animal.size and abs(sx - animal.x) <= 1.6 * animal.size)


class SunThird:
    """One instance per run, for the sunlit second and third wave in place of the plain daylight search.

    23:35: 6 of 14 with 11 needed. Third wave, 15 screenshots, no tap: two clouds walked beside a counted one
    for six seconds with coiled horns and no star. Each was taken for counted on the screenshots where the
    neighbour's star came near, and that is remembered for 2.6 s.
    """

    def __init__(self):
        self.flock = SunlitFlock()
        self.ground = Ground()
        self.landing = Landing()
        # Star-like marks followed over the screenshots: [x, y, stamp, dx, dy, sightings, scenery, owner].
        self.marks = []
        # id(track) -> [(stamp, x)] of its head, for the pace check.
        self.paths = {}

    def reset(self):
        """After a pause, a screenshot off the pasture or another light."""
        self.flock.reset()
        self.ground.previous = None
        self.marks = []
        self.paths = {}

    def note(self, when, point):
        """A tap sent by another search. The cloud under it is left alone until its star can show."""
        self.flock.note(when, point)

    def _follow(self, stars, now):
        """Match this screenshot's stars to the marks. Returns the marks seen now, one per star."""
        seen, taken = [], set()
        for star in stars:
            best = None
            for index, mark in enumerate(self.marks):
                dt = now - mark[2]
                if index in taken or not 0 < dt <= 1.6:
                    continue
                known = mark[5] > 1
                error = abs(star[0] - mark[0] - mark[3] * dt)
                if (error <= (22 + 110 * dt if known else 30 + 300 * dt) and abs(star[1] - mark[1] - mark[4] * dt) <= 16
                        and (best is None or error < best[0])):
                    best = error, index
            if best:
                mark = self.marks[best[1]]
                taken.add(best[1])
                dt = now - mark[2]
                mark[:6] = star[0], star[1], now, (star[0] - mark[0]) / dt, (star[1] - mark[1]) / dt, mark[5] + 1
            else:
                mark = [star[0], star[1], now, 0., 0., 1, None, None]
                self.marks.append(mark)
                taken.add(len(self.marks) - 1)
            seen.append((mark, star))
        self.marks = [mark for mark in self.marks if now - mark[2] <= 2.4]
        return seen

    def _mark_counted(self, image, now):
        """Give every star to one followed animal and stamp it as counted."""
        view = image[_TOP:_BOTTOM]
        stars = [(x, y + _TOP, w, h) for x, y, w, h in _stars(view, *cv2.split(view))]
        current = [track for track in self.flock.tracks if track.stamp == now]
        for mark, star in self._follow(stars, now):
            hosts = [track for track in current if _hosts(star, track.cloud)]
            # Seen twice with no animal under it: a hay bale's top, a lit stalk. Scenery from then on.
            if mark[5] <= 2 and mark[6] is None:
                if hosts:
                    mark[6] = False
                elif mark[5] == 2:
                    mark[6] = True
            if mark[6]:
                continue
            # The cloud that has carried it keeps it while it still does. A second head
            # passing under the same star is not counted for that.
            owner = [track for track in hosts if id(track) == mark[7]]
            if owner:
                hosts = owner
            elif len(hosts) == 1:
                mark[7] = id(hosts[0])
            for track in hosts:
                track.starred = now

    def _pace(self, track, now):
        """Pixels per second of the head over the last 1.3 s, or None before three sightings .6 s apart.

        Three of the first five taps at 23:35 were led by half the true pace: a cloud walking in from the edge
        shows more of itself each time and its middle lags, and single steps of a head scatter by 50px/s.
        In the third wave a cypress crossing the foreground also carried the measured ground off by 100px/s.
        The head's own path over a second has neither fault.
        """
        path = [step for step in self.paths.get(id(track), ()) if now - step[0] <= 1.3]
        if len(path) < 3 or path[-1][0] != now or path[-1][0] - path[0][0] < .6:
            return None
        return (path[-1][1] - path[0][1]) / (path[-1][0] - path[0][0])

    def _aim(self, track, when, pace, placed):
        """Where the head will be when a tap sent at `when` lands, or None when that cannot be vouched for."""
        cloud = track.cloud
        lead = when - track.stamp + self.landing.seconds
        if not 0 < lead <= 1.6 or abs(pace) > 320:
            return None
        x, y = round(cloud.x + pace * lead), cloud.y
        if not tap_area(x, y) or any(math.hypot(x - u, y - v) < 36 for u, v in placed):
            return None
        velocity = self.flock.velocity(track)
        off = abs(pace - velocity[0]) if velocity else 0.
        need = _ROOM + self.landing.spread * abs(pace) + 10 * self.flock.strikes + math.hypot(*track.drift) * lead
        # No more than 72px around a head are ever looked at. A large cloud close to the rail with all
        # of that free asked for 100–120 and was never tapped: 23:35 second wave, 18:36 on the other board.
        # Its own body is wider than the rest of that error.
        if cloud.room == ROOM and cloud.size >= 40 and off <= 80:
            need = min(need, ROOM)
        if cloud.room < need:
            return None
        for sent, u, v in self.flock.others:
            dx, dy = self.flock._carried(v, sent)
            if when - sent <= 1.9 and math.hypot(u + dx - cloud.x, v + dy - cloud.y) <= 55:
                return None
        return x, y

    def observe(self, image, now, observe_only, strikes=0, sent=0):
        """
        Args:
            image: Screenshot, RGB
            now (float): `time.monotonic()` of the screenshot
            observe_only (bool): True while nothing may be tapped: unread wave or score, a falling score
            strikes (int): Points seen to disappear on this run
            sent (int): Taps another search has already sent on this screenshot

        Returns:
            list[tuple]: Points to tap now, at most two less `sent`, one once a point was lost. The caller
                sends them. Empty off the sunlit straw, where everything followed is forgotten.
        """
        from tasks.explore.minigames.count_cloud import _crowded

        if game_lang() != 'cn' or getattr(image, 'shape', None) != (720, 1280, 3) or not sunlit_field(image):
            self.reset()
            return []
        self.flock.strikes = max(0, int(strikes))
        self.landing.observe(image, now)
        clouds, bodies = sunlit_flock(image)
        # Stars are given out below, once it is known which animal is which.
        self.flock.observe([cloud._replace(counted=False) for cloud in clouds], now, self.ground.shift(image),
                           [body._replace(counted=False) for body in bodies])
        self._mark_counted(image, now)
        live = {id(track) for track in self.flock.tracks}
        self.paths = {key: path for key, path in self.paths.items() if key in live}
        for track in self.flock.tracks:
            if track.stamp == now:
                self.paths.setdefault(id(track), []).append((now, track.cloud.x))
        placed = []
        if not observe_only and self.flock.strikes < GIVE_UP:
            ready = [track for track in self.flock.tracks if self.flock._ready(track, now)]
            ready.sort(key=self.flock._time_left)
            for track in ready:
                if len(placed) + sent >= (1 if self.flock.strikes else TAPS_PER_FRAME):
                    break
                when = time.monotonic()
                pace = self._pace(track, now)
                if when - now >= .3 or pace is None:
                    continue
                point = self._aim(track, when, pace, placed)
                if point is None or _crowded(image, track.cloud, (track.cloud.x, track.cloud.y)):
                    continue
                self.flock.tapped(track, when)
                self.landing.sent(when, point)
                placed.append(point)
        self.landing.rest(time.monotonic())
        return placed
