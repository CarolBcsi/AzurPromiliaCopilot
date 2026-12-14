"""PL20403, third wave on the olive pasture: the horn search beside the older one, which tapped once in 6.5 s."""
import time

import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.cloud_dusk import _DARKEST, _fleece, _mixed, _stars
from tasks.explore.minigames.cloud_flock import Ground, Landing, SunlitFlock
from tasks.explore.minigames.cloud_sunlit import _BOTTOM, _SQUARE, _TOP, flock


def _pasture(image):
    """Middle colour of the lower view."""
    return tuple(int(v) for v in np.median(image[284:539:4, 100:1180:4].reshape(-1, 3), axis=0))


def olive_field(image):
    """The pasture of the third wave from morning to night, where it is olive: a little greener than red.

    Seven recordings from 10:33 to 22:56: (71–89, 76–95, 50–75), down to (46,54,44) in shade. On four
    afternoons it was straw in fading light, (101–117, 84–92, 46–58), redder than green: not this search's.
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    red, green, blue = _pasture(image)
    return 40 <= green <= 110 and 2 <= green - red <= 12 and green - blue >= 8


def olive_flock(image):
    """Horned clouds and hornless pale bodies there, as `dusk_flock` reports them on the green pasture."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return [], []
    view = image[_TOP:_BOTTOM]
    tint = _fleece(view)
    if tint is None:
        return [], []
    r, g, b = cv2.split(view)
    scale = np.arange(256, dtype=np.float32)[:, None] * (200. / tint)
    nr, ng, nb = (cv2.LUT(channel, np.clip(scale[:, i], 0, 255).astype(np.uint8))
                  for i, channel in enumerate((r, g, b)))
    low, high = cv2.min(cv2.min(nr, ng), nb), cv2.max(cv2.max(nr, ng), nb)
    fleece = ((low >= 158) & (cv2.subtract(high, low) <= 30)).astype(np.uint8)
    horn = ((high >= 96) & (high <= 168) & (cv2.subtract(ng, nr) <= 4) & (cv2.subtract(nb, nr) <= 4)
            & (cv2.subtract(nr, nb) <= 36) & (cv2.subtract(g, r) <= 2)).astype(np.uint8)
    ground = (cv2.subtract(g, r) >= 3) & (cv2.subtract(g, b) >= 8)
    ground |= (cv2.subtract(b, r) >= 40) & (cv2.subtract(g, r) >= 40)
    # 22:56: grass (82,85,63) is 3 greener than red, the least that rule takes,
    # and half of it stayed an object: 14–41px of free ground around clouds
    # with nothing near them. Whatever is as dim as most of the lower view and
    # tinted like it is that grass. Horn and fence are redder than green, a pot
    # and the shaded side of a pale kibo bluer.
    red, green, blue = _pasture(image)
    if 2 <= green - red <= 12 and green - blue >= 8:
        dim = cv2.max(cv2.max(r, g), b) <= 1.6 * green + 30
        slack = green - red - 5
        greenish = cv2.subtract(g, r) >= slack if slack > 0 else cv2.subtract(r, g) <= -slack
        ground |= dim & greenish & (cv2.subtract(g, b) >= max(4, green - blue - 12))
    coat = np.clip(nr.astype(np.int16) - nb + 100, 0, 255).astype(np.uint8), 96
    clouds, bodies = flock(cv2.merge((nr, ng, nb)), fleece, horn, (~ground).astype(np.uint8), _stars(r, g, b),
                           _DARKEST, coat)
    pale = cv2.morphologyEx(fleece, cv2.MORPH_CLOSE, _SQUARE)
    white = cv2.subtract(ng, nr)
    return [cloud._replace(coiled=False, room=0) if cloud.coiled and _mixed(pale, white, cloud.box) else cloud
            for cloud in clouds], bodies


class ThirdWave:
    """One instance per run. Called on every screenshot of the third wave after the older search has chosen.

    Its own tap is sent only where the older search has none, and only at a cloud whose coiled horn showed on
    this screenshot and an earlier one, that carries no star, stands alone in its outline, has free ground
    around its head and was not tapped by either search a moment ago.
    """

    def __init__(self):
        self.flock = SunlitFlock()
        self.ground = Ground()
        self.landing = Landing()

    def reset(self):
        """After a pause or a screenshot off the pasture."""
        self.flock.reset()
        self.ground.previous = None

    def note(self, tap):
        """Retain a planned tap without delaying the existing search for another image pass."""
        now = time.monotonic()
        self.flock.note(now, tap)
        self.landing.rest(now)

    def observe(self, image, hits, now, tap, observe_only, strikes=0):
        """
        Args:
            image: Screenshot, RGB
            hits: The older search's sightings, unused: this search reads the screenshot itself
            now (float): `time.monotonic()` of the screenshot
            tap (tuple | None): What the older search will tap
            observe_only (bool): True while nothing may be tapped: unread wave or score, a falling score, a
                screenshot gone stale
            strikes (int): Points seen to disappear on this run. Each asks for 10px more free ground.

        Returns:
            tuple | None: `tap` where there is one, else this search's own point, else None
        """
        from tasks.explore.minigames.count_cloud import _crowded

        if game_lang() != 'cn' or not olive_field(image):
            self.reset()
            return tap
        self.flock.strikes = max(0, int(strikes))
        self.landing.observe(image, now)
        clouds, bodies = olive_flock(image)
        ready = self.flock.observe(clouds, now, self.ground.shift(image), bodies)
        if tap:
            # The cloud under it is the older search's until its star can show.
            self.note(tap)
            return tap
        point = None
        if not observe_only:
            for track in ready:
                when = time.monotonic()
                if when - now >= .3:
                    break
                point = self.flock.aim(track, when, self.landing.seconds, (), self.landing.spread)
                if point is not None and not _crowded(image, track.cloud, (track.cloud.x, track.cloud.y)):
                    self.flock.tapped(track, when)
                    self.landing.sent(when, point)
                    break
                point = None
        self.landing.rest(time.monotonic())
        return point
