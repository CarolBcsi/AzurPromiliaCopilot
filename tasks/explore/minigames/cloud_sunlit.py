"""Find 浮云 on the sunlit straw of PL20403 and PL20406 by the taupe horns on their white fleece."""
from typing import NamedTuple

import cv2
import numpy as np

# The rail HUD covers the rows above and below. Taps stay further inside.
_TOP, _BOTTOM = 96, 600
_SQUARE = np.ones((3, 3), np.uint8)
_BAND = np.ones((5, 5), np.uint8)
_WARM = 22
_TAIL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (45, 45))
# How far around a head the ground is searched for anything else.
ROOM = 72


class Fleece(NamedTuple):
    x: int
    y: int
    size: int
    confidence: float
    box: tuple[int, int, int, int]
    counted: bool
    # A horn seen as a ring around a pale centre. 09:03: white 咩嗷仔 with
    # cream horns and grey faces passed as horned and cost a point each.
    coiled: bool = False
    # Pixels from the head to the nearest thing that is neither ground nor a coiled 浮云.
    room: int = 0


def sunlit_field(image):
    """Golden straw fills the lower view. 06:57 and 18:10: 31–80%. Dusk and late afternoon: at most 1%."""
    r, g, b = (channel[255:560:4, 30:1240:4] for channel in cv2.split(image))
    straw = (r >= 145) & (g >= 100) & (cv2.subtract(r, g) > 22) & (cv2.subtract(g, b) > 32)
    return float(straw.mean()) >= .20


def _stars(view, r, g, b):
    """Orange cores enclosed by a pale rim. Sunlit straw reaches the same orange without the rim."""
    rg, gb = cv2.subtract(r, g), cv2.subtract(g, b)
    core = ((r >= 240) & (g >= 160) & (g <= 206) & (b >= 55) & (b <= 138) & (rg >= 46) & (gb >= 52)).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(core)
    found = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (6 <= w <= 24 and 6 <= h <= 24 and area >= max(30, .42 * w * h) and .5 <= w / h <= 2.
                and x >= 3 and y >= 3 and x + w + 3 <= view.shape[1] and y + h + 3 <= view.shape[0]):
            continue
        rim = cv2.inRange(view[y-3:y+h+3, x-3:x+w+3], (244, 198, 128), (255, 255, 255))
        rim[3:-3, 3:-3] = 0
        # 06:57, 106 star views: .15–.96 of the border. Straw highlights: at most .02.
        if cv2.countNonZero(rim) >= .15 * (6 * (w + h) + 36):
            found.append((x + w / 2, y + h / 2, w, h))
    # 18:36: five taps of thirty went to clouds that carried a star. In that
    # light the rim is as orange as the core, (235,182,104) fading to
    # (246,203,158), and reached 5–11% of the border. Such a star is a compact
    # pale orange blob with the saturated core as 41–52% of it. Straw gives one
    # such blob a screenshot somewhere on the pasture; over a head it only
    # withholds a tap.
    pale = ((r >= 226) & (g >= 160) & (g <= 214) & (b >= 55) & (b <= 160) & (rg >= 34) & (gb >= 44)).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(pale)
    for label, (x, y, w, h, area) in enumerate(stats[1:].tolist(), 1):
        if not (8 <= w <= 24 and 8 <= h <= 24 and area >= max(40, .42 * w * h) and .6 <= w / h <= 1.6):
            continue
        inside = core[y:y+h, x:x+w] & (labels[y:y+h, x:x+w] == label).astype(np.uint8)
        if (max(20, .25 * area) <= cv2.countNonZero(inside) <= .7 * area
                and all(abs(x + w / 2 - sx) > 8 or abs(y + h / 2 - sy) > 8 for sx, sy, _, _ in found)):
            found.append((x + w / 2, y + h / 2, w, h))
    return found


def _horns(taupe, blob, fill, hull_area):
    """Taupe coils inside the convex outline. Shading stays on the rim and rainbows are thin."""
    _, labels, stats, centres = cv2.connectedComponentsWithStats(taupe & fill)
    horns = []
    for label, ((u, v, w, h, area), centre) in enumerate(zip(stats[1:].tolist(), centres[1:]), 1):
        # A far animal behind a large pale kibo shares its outline but keeps a small coil.
        if area < max(16, min(110, .026 * hull_area)) or min(w, h) < 6 or not .4 <= w / h <= 2.5:
            continue
        v1, u1 = max(0, v - 3), max(0, u - 3)
        piece = (labels[v1:v+h+3, u1:u+w+3] == label).astype(np.uint8)
        band = cv2.dilate(piece, _BAND) - piece
        enclosed = cv2.countNonZero(band & blob[v1:v+h+3, u1:u+w+3]) / max(1, cv2.countNonZero(band))
        if enclosed < .28:
            continue
        horns.append((float(centre[0]), float(centre[1]), max(w, h), area, enclosed))
    return horns


def _coiled(taupe, tone, fill, hull_area, darkest):
    """The spiral of a grown 浮云: dark taupe closed around a pale centre."""
    inside = taupe & fill
    # 09:03, 201 starred views against ten penalised lambs: horn pixels average
    # 144–163 on the grown animal, 162–173 on the lamb's shaded cream.
    if not cv2.countNonZero(inside) or cv2.mean(tone, mask=inside)[0] > darkest:
        return False
    _, labels, stats, _ = cv2.connectedComponentsWithStats(inside)
    need = max(6., .014 * hull_area)
    for label, (u, v, w, h, area) in enumerate(stats[1:].tolist(), 1):
        if area < 14 or min(w, h) < 6:
            continue
        piece = (labels[v:v+h, u:u+w] == label).astype(np.uint8)
        outlines, order = cv2.findContours(piece, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        hole = sum(cv2.contourArea(outline) + len(outline) / 2
                   for outline, (_, _, _, parent) in zip(outlines, order[0]) if parent >= 0)
        # Starred views: 8–149px enclosed. Lambs: 0–8px in outlines of 650–1000px.
        if hole >= need:
            return True
    return False


def _rings(taupe, tone, fill, hull_area, darkest):
    """Centres of the coils in an outline: each a horn-dark piece closed around a pale centre."""
    # 09:03, 130 starred outlines against nine penalised lambs. A lamb's shaded
    # cream closes around at most 8px and averages 163–177. Judging each piece
    # on its own, and asking a large body for no more than a far one's coil,
    # admits 99 of the 130 where the whole-outline rule admitted 75: a pale
    # flank or a tail ball in the outline no longer hides the horn.
    _, labels, stats, centres = cv2.connectedComponentsWithStats(taupe & fill)
    need = max(6., min(18., .014 * hull_area))
    rings = []
    for label, ((u, v, w, h, area), centre) in enumerate(zip(stats[1:].tolist(), centres[1:]), 1):
        if area < 14 or min(w, h) < 6:
            continue
        piece = (labels[v:v+h, u:u+w] == label).astype(np.uint8)
        outlines, order = cv2.findContours(piece, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        hole = sum(cv2.contourArea(outline) + len(outline) / 2
                   for outline, (_, _, _, parent) in zip(outlines, order[0]) if parent >= 0)
        if hole >= need and cv2.mean(tone[v:v+h, u:u+w], mask=piece)[0] <= darkest:
            rings.append((float(centre[0]), float(centre[1]), max(w, h)))
    return rings


def _mixed(patch, blob):
    """A white kibo in the same outline as the cloud: more than a sixth of the fleece is white, not cream."""
    # 18:36: four taps of thirty cost a point each, three of the first nine. Each
    # time a white kibo touched the cloud, the outline held both and the one
    # coil, and the tap, drawn towards the middle of the outline or led by its
    # pace, landed on the kibo. Cream (241,222,204) is 17–22 redder than green,
    # the white coat (248,239,226) 9–10. White share of the four outlines:
    # 19–44%. Of the 16 outlines whose tap scored: 0–12%, twice 19% and 32%,
    # both with a pale kibo against the cloud.
    white = (cv2.subtract(patch[..., 0], patch[..., 1]) < 12).astype(np.uint8)
    return cv2.countNonZero(white & blob) > .16 * cv2.countNonZero(blob)


def _own(shape, fill, origin, corner):
    """This animal's convex outline, pasted into a window whose top left corner is given."""
    x1, y1 = origin
    left, top = corner
    own = np.zeros(shape, np.uint8)
    u1, v1 = max(left, x1), max(top, y1)
    u2, v2 = min(left + shape[1], x1 + fill.shape[1]), min(top + shape[0], y1 + fill.shape[0])
    if u2 > u1 and v2 > v1:
        own[v1-top:v2-top, u1-left:u2-left] = fill[v1-y1:v2-y1, u1-x1:u2-x1]
    return own


def _clear(foreign, fill, origin, size):
    """Take a coiled 浮云 out of the objects. Tapping one costs nothing, whichever it is."""
    # Horns, face and legs reach beyond the fleece by up to half the body's height.
    reach = min(40, round(4 + .45 * size))
    x1, y1 = max(0, origin[0] - reach), max(0, origin[1] - reach)
    window = foreign[y1:origin[1]+fill.shape[0]+reach, x1:origin[0]+fill.shape[1]+reach]
    own = _own(window.shape, fill, origin, (x1, y1))
    window[cv2.dilate(own, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * reach + 1, 2 * reach + 1))) > 0] = 0


def _room(foreign, pale, fill, origin, centre, area, body=None):
    """Distance from the head to the nearest object that is neither ground nor a coiled 浮云."""
    cx, cy = round(centre[0]), round(centre[1])
    left, top = max(0, cx - ROOM), max(0, cy - ROOM)
    window = foreign[top:cy+ROOM+1, left:cx+ROOM+1]
    near = cv2.dilate(_own(window.shape, fill, origin, (left, top)), _TAIL)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(window)
    room = ROOM
    for label, (u, v, w, h, pixels) in enumerate(stats[1:].tolist(), 1):
        if pixels < (30 if body is not None else 14):
            continue
        piece = labels[v:v+h, u:u+w] == label
        # Its own tail is a small ball of the same fleece right behind it. 22:28:
        # a pale kibo a fifth of the body's size stood there instead.
        ys, xs = np.nonzero(piece)
        if (pixels <= .25 * area and np.any(near[v:v+h, u:u+w][piece])
                and np.count_nonzero(pale[top+v:top+v+h, left+u:left+u+w][piece]) >= .6 * pixels):
            if pixels <= .14 * area:
                continue
            # 14:37: a tail ball a fifth of its body kept a clear cloud waiting for
            # eight screenshots. Up to a quarter, it must lie straight behind the
            # body as seen from the head, where a tail is and a neighbour seldom.
            if body is not None:
                ahead = body[0] - cx, body[1] - cy
                behind = xs.mean() + u + left - body[0], ys.mean() + v + top - body[1]
                span = np.hypot(*ahead) * np.hypot(*behind)
                if span and (ahead[0] * behind[0] + ahead[1] * behind[1]) / span >= .6:
                    continue
        room = min(room, float(np.hypot(xs + u + left - cx, ys + v + top - cy).min()))
    return int(room)


def _starred(stars, box):
    """A star floats on the head: on or just above the upper fleece."""
    x, y, w, h = box
    return any(x - 8 - .2 * w <= sx <= x + w + 8 + .2 * w and y - 30 - sh <= sy <= y + .45 * h
               for sx, sy, _, sh in stars)


def sunlit_flock(image) -> tuple[list[Fleece], list[Fleece]]:
    """Horned clouds, then warm bodies whose horns are hidden. A body can only continue a cloud already followed."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return [], []
    view = image[_TOP:_BOTTOM]
    r, g, b = cv2.split(view)
    rg, gb = cv2.subtract(r, g), cv2.subtract(g, b)
    # 06:57 fleece (247,229,205), shaded (219,191,179). Straw (224,167,77) and sand (252,210,162).
    warmth = cv2.subtract(r, b)
    fleece = ((b >= 172) & (r >= 212) & (warmth <= 80) & (cv2.subtract(b, g) <= 6)).astype(np.uint8)
    # Horn (163,133,107) to (191,168,150). Blends of fleece and straw keep G-B above 46.
    taupe = ((r >= 105) & (r <= 212) & (rg >= 12) & (rg <= 48) & (gb >= 8) & (gb <= 46)
             & (b >= 66) & (b <= 170)).astype(np.uint8)
    # Straw and its shadows, grass and the river. Everything else is an object.
    ground = ((warmth >= 60) & (cv2.subtract(g, r) <= 10)) | ((g >= r) & (gb >= 40))
    ground |= (cv2.subtract(g, r) >= 35) & (cv2.subtract(b, r) >= 35)
    # The shadow an animal casts on the straw is dark olive. A grey kibo is as dark but neutral.
    ground |= (cv2.max(r, g) <= 120) & (cv2.subtract(cv2.max(r, g), b) >= 18)
    # 14:37: the shallows (148,158,131) to (119,140,125) and the wet sand
    # (165,160,140) along the bank were neither, and every cloud near the river
    # lost its free ground to them. No kibo is greener than it is red and blue.
    ground |= (cv2.subtract(g, r) >= 8) & (cv2.subtract(g, b) >= 6) & (g <= 200)
    ground |= (warmth >= 20) & (cv2.absdiff(r, g) <= 12) & (b >= 110) & (r <= 200)
    # The winged pale kibo carries grey marks inside its outline, but its
    # coat is neutral: R-B 6–16 against 30–45 for fleece in the same light.
    return flock(view, fleece, taupe, (~ground).astype(np.uint8), _stars(view, r, g, b), 161, (warmth, _WARM),
                 daylight=True)


def flock(view, fleece, taupe, foreign, stars, darkest, coat=None, *,
          daylight=False) -> tuple[list[Fleece], list[Fleece]]:
    """The search itself, once the light has said what fleece, horn and ground look like.

    `daylight` turns on what was measured on the sunlit recordings only: coils
    judged piece by piece, a head seen from the front, and a larger tail ball.
    """
    fleece = cv2.morphologyEx(fleece, cv2.MORPH_CLOSE, _SQUARE)
    tone = cv2.transform(view, np.full((1, 3), 1 / 3, np.float32))
    _, labels, stats, centres = cv2.connectedComponentsWithStats(fleece)
    clouds, bodies, coils = [], [], []
    for label, ((x, y, w, h, area), centre) in enumerate(zip(stats[1:].tolist(), centres[1:]), 1):
        if not (70 <= area <= 30000 and 9 <= w <= 300 and 8 <= h <= 220):
            continue
        # 06:58 waves 3–4: a small upright kibo in a rainbow glow, 16–22px wide
        # and 24–35px tall, carries grey marks. A cloud that small is seen wider.
        if w < 28 and h > 1.25 * w:
            continue
        pad = max(4, round(.3 * max(w, h)))
        x1, y1 = max(0, x - pad), max(0, y - pad)
        x2, y2 = min(1280, x + w + pad), min(view.shape[0], y + h + pad)
        blob = (labels[y1:y2, x1:x2] == label).astype(np.uint8)
        if coat is not None and cv2.mean(coat[0][y1:y2, x1:x2], mask=blob)[0] < coat[1]:
            continue
        outline, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        fill = np.zeros_like(blob)
        cv2.fillConvexPoly(fill, cv2.convexHull(np.vstack(outline)), 1)
        hull_area = cv2.countNonZero(fill)
        horns = _horns(taupe[y1:y2, x1:x2], blob, fill, hull_area)
        if not horns:
            # 06:58: an animal turning its back hid both coils for one screenshot.
            box = x, y, w, h
            bodies.append(Fleece(round(centre[0]), round(centre[1]) + _TOP, max(6, round(.5 * min(w, h))), 0.,
                                 (x, y + _TOP, w, h), _starred(stars, box)))
            continue
        # Two coils of one head lie within two diameters. Touching animals are further apart.
        horns.sort(key=lambda horn: -horn[3])
        heads = []
        for horn in horns:
            if all(np.hypot(horn[0] - other[0], horn[1] - other[1]) > 2.1 * max(horn[2], other[2])
                   for other in heads):
                heads.append(horn)
        rings = (_rings(taupe[y1:y2, x1:x2], tone[y1:y2, x1:x2], fill, hull_area, darkest)
                 if daylight else None)
        if rings and len(heads) == 2:
            # 14:37 f76: a cloud facing the camera shows a coil on either side of
            # its face, three diameters apart, and was taken for two animals in
            # one outline. Both must be coils, level, and the outline one body's.
            (ax, ay, ad, *_), (bx_, by_, bd, *_) = heads
            wide = max(ad, bd)
            if (abs(ay - by_) <= .7 * wide and np.hypot(ax - bx_, ay - by_) <= 3.6 * wide
                    and max(w, h) <= 5.2 * wide and min(ad, bd) >= .5 * wide
                    and all(any(np.hypot(rx - px, ry - py) <= .6 * wide for rx, ry, _ in rings)
                            for px, py in ((ax, ay), (bx_, by_)))):
                heads = [((ax + bx_) / 2, (ay + by_) / 2, wide, heads[0][3], heads[0][4])]
        for hx, hy, diameter, horn_area, enclosed in heads:
            if len(heads) == 1:
                cx, cy = centre[0] - x1, centre[1] - y1
                bx, by, bw, bh = x, y, w, h
            else:
                reach = round(1.5 * diameter)
                u1, v1 = max(0, round(hx) - reach), max(0, round(hy) - reach)
                mass = cv2.moments(blob[v1:round(hy)+reach, u1:round(hx)+reach], binaryImage=True)
                if not mass['m00']:
                    continue
                cx, cy = u1 + mass['m10'] / mass['m00'], v1 + mass['m01'] / mass['m00']
                bw = bh = 2 * reach
                bx, by = x1 + round(cx) - reach, y1 + round(cy) - reach
            # A pale kibo in front of the flock can join the outline. 09:02: a tap
            # on the middle of such an outline landed on the lamb. Stay on the
            # head, half a coil from the horn towards the body.
            away = float(np.hypot(cx - hx, cy - hy))
            if away > .5 * diameter:
                cx, cy = hx + (cx - hx) * .5 * diameter / away, hy + (cy - hy) * .5 * diameter / away
            size = max(6, round(.5 * min(bw, bh)))
            confidence = min(.99, .7 + .5 * enclosed * min(1., horn_area / max(1., .05 * area)))
            # Two animals in one outline cannot be told apart well enough to tap either.
            if rings is None:
                coiled = len(heads) == 1 and _coiled(taupe[y1:y2, x1:x2], tone[y1:y2, x1:x2], fill, hull_area,
                                                     darkest)
            else:
                coiled = len(heads) == 1 and bool(rings) and not _mixed(view[y1:y2, x1:x2], blob)
            if coiled:
                _clear(foreign, fill, (x1, y1), size)
                body = (centre[0], centre[1]) if daylight else None
                coils.append((len(clouds), fill, (x1, y1), (cx + x1, cy + y1), area, body))
            clouds.append(Fleece(round(cx) + x1, round(cy) + y1 + _TOP, size, confidence,
                                 (bx, by + _TOP, bw, bh), _starred(stars, (bx, by, bw, bh)), coiled))
    for index, fill, origin, centre, area, body in coils:
        clouds[index] = clouds[index]._replace(room=_room(foreign, fleece, fill, origin, centre, area, body))
    # Both coils of a wide head can pass as two animals a few pixels apart.
    clouds.sort(key=lambda cloud: -cloud.confidence)
    kept = []
    for cloud in clouds:
        if all(np.hypot(cloud.x - other.x, cloud.y - other.y) > .8 * max(cloud.size, other.size) for other in kept):
            kept.append(cloud)
    return kept, bodies


def sunlit_clouds(image) -> list[Fleece]:
    """Warm white bodies that carry at least one horn. White 咩嗷仔, pale balls and horses have none."""
    return sunlit_flock(image)[0]
