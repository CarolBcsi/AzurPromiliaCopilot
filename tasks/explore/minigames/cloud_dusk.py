"""The same horned 浮云 on PL20406's green pasture from dusk into night, in whatever tint the fleece has then."""
import cv2
import numpy as np

from tasks.explore.minigames.cloud_sunlit import _BOTTOM, _TOP, flock

# Mean grey of the horn pixels inside an outline once the fleece is scaled to 200.
# 11:28 and 22:28, 809 horned outlines: 125–156, median 138. Daylight lambs sat a tenth above the grown horn.
_DARKEST = 150


def dusk_field(image):
    """Dim grass, greener than it is red or blue, in the lower view.

    11:28 and 22:28: 37–75% of it. 12:15, darker by the wave and under smoke at the end: 28–70%.
    Daylight straw: at most 18%, and daylight is ruled out before this is asked.
    """
    r, g, b = (channel[284:539:4, 100:1180:4] for channel in cv2.split(image))
    grass = (cv2.subtract(g, r) >= 5) & (cv2.subtract(g, b) >= 5) & (g <= 140)
    return float(grass.mean()) >= .22


def _fleece(view):
    """The tint of the brightest pale bodies in this screenshot, or None when there are none to go by."""
    sample = view[54:484:4, 30:1250:4].reshape(-1, 3)
    low, high = sample.min(axis=1), sample.max(axis=1).astype(np.int16)
    pale = sample[(high - low <= .22 * high) & (sample.sum(axis=1) >= 360)]
    if len(pale) < 12:
        return None
    tone = pale.sum(axis=1)
    tint = np.median(pale[tone >= np.percentile(tone, 60)], axis=0)
    # 11:28 (192,197,207), bluish. 12:15 (195,185,183), warm. A banner or a result page is brighter and yellow.
    if not 150 <= tint.mean() <= 235 or tint.max() - tint.min() > 30:
        return None
    return tint


def _stars(r, g, b):
    """Nothing else on the grass is orange, so the pale rim needed in daylight is not asked for."""
    core = ((r >= 225) & (g >= 150) & (g <= 215) & (b >= 55) & (b <= 150)
            & (cv2.subtract(r, g) >= 40) & (cv2.subtract(g, b) >= 45)).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(core)
    return [(x + w / 2, y + h / 2, w, h) for x, y, w, h, area in stats[1:].tolist()
            if 5 <= w <= 24 and 5 <= h <= 24 and area >= max(20, .42 * w * h) and .5 <= w / h <= 2.]


def dusk_flock(image):
    """Horned clouds and hornless pale bodies, as `sunlit_flock` reports them in daylight."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return [], []
    view = image[_TOP:_BOTTOM]
    tint = _fleece(view)
    if tint is None:
        return [], []
    r, g, b = cv2.split(view)
    # Scale every channel so that this evening's fleece reads (200,200,200). The
    # horn is then the same warm grey whether the light was blue or pink.
    scale = np.arange(256, dtype=np.float32)[:, None] * (200. / tint)
    nr, ng, nb = (cv2.LUT(channel, np.clip(scale[:, i], 0, 255).astype(np.uint8))
                  for i, channel in enumerate((r, g, b)))
    low, high = cv2.min(cv2.min(nr, ng), nb), cv2.max(cv2.max(nr, ng), nb)
    fleece = ((low >= 158) & (cv2.subtract(high, low) <= 30)).astype(np.uint8)
    # 11:29 horn (140,130,128) on fleece (192,197,207): .73, .66 and .62 of it. Never
    # greener than it is red, which lit grass always is.
    horn = ((high >= 96) & (high <= 168) & (cv2.subtract(ng, nr) <= 4) & (cv2.subtract(nb, nr) <= 4)
            & (cv2.subtract(nr, nb) <= 36) & (cv2.subtract(g, r) <= 2)).astype(np.uint8)
    # Grass and its lit blades, the teal river. A shadow is dark green. A black kibo is not green
    # and a pale blue one has more red than the river.
    ground = (cv2.subtract(g, r) >= 3) & (cv2.subtract(g, b) >= 8)
    ground |= (cv2.subtract(b, r) >= 40) & (cv2.subtract(g, r) >= 40)
    scaled = cv2.merge((nr, ng, nb))
    return flock(scaled, fleece, horn, (~ground).astype(np.uint8), _stars(r, g, b), _DARKEST)
