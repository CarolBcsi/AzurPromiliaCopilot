"""The same horned 浮云 on PL20406's green pasture from dusk into night, in whatever tint the fleece has then."""
import cv2
import numpy as np

from tasks.explore.minigames.cloud_sunlit import _BOTTOM, _SQUARE, _TOP, flock

# Mean grey of the horn pixels inside an outline once the fleece is scaled to 200.
# 11:28 and 22:28, 809 horned outlines: 125–156, median 138. Daylight lambs sat a tenth above the grown horn.
_DARKEST = 150


def _night(image):
    """The middle colour of the lower view when night has fallen on the pasture, else None.

    16:47, every wave: grass from (39,59,51) to (35,44,41), dark and at most 11
    greener than blue. 11:28, 12:15 and 22:28, dusk: green 62–99 and 13–35 over
    blue, where the rules for dusk hold and nothing here is to change. 14:38,
    late daylight under smoke: (100,86,52), red.
    """
    red, green, blue = (int(v) for v in np.median(image[284:539:4, 100:1180:4].reshape(-1, 3), axis=0))
    if green <= 60 and green - red >= 4 and 0 <= green - blue < 12:
        return red, green, blue
    return None


def dusk_field(image):
    """Dim grass in the lower view.

    Greener than red and blue by 5: 37–75% of it at 11:28 and 22:28, 28–70% at
    12:15 under smoke, at most 18% in daylight, which is ruled out before this
    is asked. 16:48, night: grass (35,44,41) is 3 greener than blue, the share
    fell to 16–21% through the last wave and the horn search was reset on every
    other screenshot: 12 of 24 seen, no tap. There the middle colour decides.
    """
    view = image[284:539:4, 100:1180:4]
    r, g, b = cv2.split(view)
    grass = (cv2.subtract(g, r) >= 5) & (cv2.subtract(g, b) >= 5) & (g <= 140)
    return float(grass.mean()) >= .22 or _night(image) is not None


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
    # 12:15 and 19:37, last wave: a speckled pale kibo lying in tall grass passed
    # for a coil on five to seven screenshots, with up to 54px of free ground.
    # Once scaled its coat is 4–11 bluer than red; a starred cloud's is +5 to
    # +13 on those evenings, and under -4 for one in twenty on the bluest.
    coat = np.clip(nr.astype(np.int16) - nb + 100, 0, 255).astype(np.uint8), 96
    night = _night(image)
    if night:
        red, green, blue = night
        # 16:47: 63% of the lower view was an object by the two rules above and a
        # cloud alone on the grass had 22–36px of free ground; 21 of 27 needed,
        # 20 counted. Grass as dark as most of the view and tinted like it.
        raw = cv2.max(cv2.max(r, g), b)
        dim = raw <= 1.6 * green + 30
        spare = green - blue - 6
        tinted = cv2.subtract(g, b) >= spare if spare > 0 else cv2.subtract(b, g) <= -spare
        ground |= dim & (cv2.subtract(g, r) >= max(2, green - red - 6)) & tinted
        # Patches of it as large as 46x32px: (31,41,40) and (37,46,43), green
        # over red and not bluer than green; blades (49,51,38), (52,53,39) and
        # (50,50,38), no redder than green and short of blue. Barrels and pots
        # (28,31,36), the only dark bodies on the four dim recordings, lean to
        # blue, as do the shaded sides of the pale kibo (82,85,94).
        dark = raw <= 110
        ground |= dark & (cv2.subtract(g, r) >= 4) & (cv2.subtract(b, g) <= 1)
        ground |= dark & (g >= r) & (cv2.subtract(g, b) >= 5)
        ground |= dim & (cv2.subtract(g, r) >= 2) & (cv2.subtract(g, b) >= 8)
        # The river (30,45,75), its bank (34,55,60) and its moonlit ripples
        # (121,159,182): one pixel in six was teal enough for dusk, and water
        # bounded every cloud grazing at the bank. A pale blue kibo
        # (149,157,178) and a ball in a teal glow (158,176,195) are neither
        # that dark nor that blue: 0–2% of each.
        ground |= dark & (cv2.subtract(g, r) >= 12) & (b >= g)
        ground |= (cv2.subtract(b, r) >= 50) & (cv2.subtract(g, r) >= 30)
    scaled = cv2.merge((nr, ng, nb))
    clouds, bodies = flock(scaled, fleece, horn, (~ground).astype(np.uint8), _stars(r, g, b), _DARKEST, coat)
    pale = cv2.morphologyEx(fleece, cv2.MORPH_CLOSE, _SQUARE)
    white = cv2.subtract(ng, nr)
    return [cloud._replace(coiled=False, room=0) if cloud.coiled and _mixed(pale, white, cloud.box) else cloud
            for cloud in clouds], bodies


def _mixed(pale, white, box):
    """A white kibo in the outline, beside the cloud or instead of it: one white patch is a fifth of the fleece."""
    # 19:36, 19 of 27 with 21 needed: two taps of the horn search in the first
    # wave cost a point each. A white lamb stood against the cloud, the outline
    # held both and the one coil, and the tap landed on the lamb. 11:28, 12:15
    # and 22:28 sent the same taps at the same two pairs. Scaled to the
    # evening's fleece the lamb is 6–7 greener than red and the cloud level.
    # Its coat is one patch, 22–47% of the outline at those pairs on four
    # evenings; a cloud's own highlights are scattered, the largest 1–3% of a
    # starred outline and over 16–21% for one in a hundred. Daylight has the
    # same rule in its own colours.
    x, y, w, h = box
    y -= _TOP
    x, y = max(0, x), max(0, y)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(pale[y:y+h, x:x+w])
    if count < 2:
        return False
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    outline = (labels == largest).astype(np.uint8)
    fleece = cv2.countNonZero(outline)
    # A lamb lying alone in the last wave, cream horn closed like a coil on two
    # screenshots: 3 greener than red over 43–57% of it in one patch, where a
    # starred cloud reaches 20–30% once in a hundred.
    for greener, share in ((4, .2), (3, .3)):
        patches = cv2.morphologyEx((white[y:y+h, x:x+w] >= greener).astype(np.uint8) & outline, cv2.MORPH_OPEN, _SQUARE)
        count, _, stats, _ = cv2.connectedComponentsWithStats(patches)
        if count > 1 and stats[1:, cv2.CC_STAT_AREA].max() >= share * fleece:
            return True
    return False
