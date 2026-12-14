"""Reacquire the opening pair of PL20403 when the field switches between shade and straw."""
import math

import cv2
import numpy as np

from module.base.lang import game_lang


def _jumping(image, point):
    """Veto an early lead on the high first silhouette. The ram reverses just before dropping."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or not point
            or not 680 <= point[0] <= 1055 or not 330 <= point[1] <= 431):
        return False
    r, g, b = cv2.split(image[281:484, 640:1240])
    low, high = cv2.min(r, cv2.min(g, b)), cv2.max(r, cv2.max(g, b))
    wool = ((low > 134) & (high - low < 53)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        x, y = round(cx) + 640, round(cy) + 281
        if (104 <= w <= 150 and 91 <= h <= 118 and 7600 <= area <= 10800
                and 742 <= x <= 1020 and 360 <= y <= 411 and math.dist(point, (x, y)) <= 65.):
            return True
    return False


def _broken_arc(image):
    """18:39. The blue strip splits into fragments over the green arch as the ram descends."""
    r, g, b = cv2.split(image[166:373, 270:1010].astype(np.int16))
    blue = ((b > 118) & (b - r > 44) & (g - r > 16) & (b - g > 8)).astype(np.uint8)
    joined = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((7, 13), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(joined)
    arcs = []
    for (_, _, w, h, n), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        x, y = round(cx) + 270, round(cy) + 166
        if not (54 <= w <= 98 and 26 <= h <= 80 and 780 <= n <= 1650 and 460 <= x <= 890 and 241 <= y <= 293):
            continue
        red, green, blue = cv2.split(image[y-12:y+50, x-39:x+40].astype(np.int16))
        if np.count_nonzero((green - red > 18) & (green - blue > 8) & (green > 115)) >= 450:
            arcs.append((x, y))
    return arcs


def _landing(image):
    """The lone first ram lands in the grass below a fading blue and green arc."""
    from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _bank_star, _crowded

    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    r, g, b = cv2.split(image[195:391, 284:956].astype(np.int16))
    blue = ((b > 124) & (b - r > 58) & (g - r > 20) & (b - g > 15)).astype(np.uint8)
    _, _, stats, centres = cv2.connectedComponentsWithStats(blue)
    arcs = []
    for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (54 <= w <= 175 and 39 <= h <= 99 and 800 <= area <= 3400):
            continue
        x, y = round(cx) + 284, round(cy) + 195
        if not 460 <= x <= 915 or not 235 <= y <= 303:
            continue
        r, g, b = cv2.split(image[y-12:y+50, x-39:x+40].astype(np.int16))
        if np.count_nonzero((g - r > 18) & (g - b > 8)) >= 260:
            arcs.append((x, y))
    broken = not arcs
    if broken:
        arcs = _broken_arc(image)
    if len(arcs) != 1:
        return None
    x, y = arcs[0]
    r, g, b = cv2.split(image[424:601, 220:908])
    low, high = cv2.min(r, cv2.min(g, b)), cv2.max(r, cv2.max(g, b))
    wool = ((low >= 137) & (high - low < 51)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    near = []
    for (_, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (66 <= w <= 127 and 50 <= h <= 98 and 2250 <= area <= 6500 and .34 < area / (w*h) < .82):
            continue
        u, v = round(cx) + 220, round(cy) + 424
        if abs(u - x) <= 140 and 246 <= v - y <= 320 and 515 <= v < 570:
            near.append(Cloud(u, v, 26, .9))
    if len(near) != 1 or _already_counted(image, near[0], sunlit=True) or _crowded(image, near[0], near[0][:2]):
        return None
    if broken and (_bank_star(image, near[0]) or _already_counted(image, near[0])):
        return None
    return x, y, near[0], broken


def _lead(image, previous, current, dt):
    """The animal doubles back under the arc. Wait until both are moving left."""
    from tasks.explore.minigames.count_cloud import _crowded

    if not previous or not current or not .19 <= dt <= 1.05:
        return None
    x, y, body, broken = current
    u, v, old, was_broken = previous
    if broken != was_broken:
        return None
    # On a fading arc, wait until the ram has actually passed
    # underneath it. Its initial rightward bounce would miss the lead.
    if broken and not (10 <= old.x - u <= 52 and -42 <= body.x - x <= 0
                       and 540 <= body.y <= 565 and 540 <= old.y <= 569):
        return None
    rail = (x - u) / dt
    speed = (body.x - old.x) / dt
    if (abs(body.x - x) > 61 or abs(body.y - old.y) > 19 or abs(y - v) > 16
            or not -185. <= rail <= -47. or not -227. <= speed <= -38. or abs(speed - rail) > 120.):
        return None
    # The rail is steadier than the fleece centre as the ram turns its head.
    point = body.x + round(max(-60., (2 * rail + speed) * .49 / 3)), body.y
    return None if _crowded(image, body, point) else point


def _low_shadow(image, centre):
    """PL20403 at sunset: lightning splits the violet strip right below the wool."""
    x, y = centre
    r, g, b = cv2.split(image[y+29:y+98, x-90:x+90].astype(np.int16))
    violet = ((b - r >= 18) & (b - g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
    if not 5100 <= cv2.countNonZero(violet) <= 9700 or np.median(g[violet != 0]) > 120:
        return False
    closed = cv2.morphologyEx(violet, cv2.MORPH_CLOSE, np.ones((7, 13), np.uint8))
    return any(u <= 15 and v <= 12 and w >= 145 and h >= 55 and area >= 5700
               for u, v, w, h, area in cv2.connectedComponentsWithStats(closed)[2][1:].tolist())


def _forked_shadow(image, centre):
    """The lightning splits the violet cloud below the distant animal, away from the fleece."""
    x, y = centre
    r, g, b = cv2.split(image[y+20:y+108, x-86:x+87].astype(np.int16))
    shadow = ((b - r >= 18) & (b - g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
    if not 2800 <= cv2.countNonZero(shadow) <= 7400:
        return False
    closed = cv2.morphologyEx(shadow, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    parts = [row for row in cv2.connectedComponentsWithStats(closed)[2][1:].tolist() if row[-1] >= 260]
    if len(parts) == 1:
        x, y, w, h, n = parts[0]
        return x <= 15 and y <= 18 and w >= 120 and h >= 50 and n >= 3600
    if len(parts) == 3:
        # A detached lower fragment remains between the two tall sides.
        left, middle, right = sorted(parts)
        u, v, w, h, n = middle
        if not (68 <= u <= 90 and v >= 50 and 23 <= w <= 40 and 15 <= h <= 26 and n <= 520):
            return False
    elif len(parts) == 2:
        left, right = sorted(parts)
    else:
        return False
    return (left[0] <= 12 and left[1] <= 20 and left[2] >= 56 and left[3] >= 48 and left[4] >= 1700
            and right[0] >= 110 and right[1] <= 26 and right[2] >= 24 and right[3] >= 16 and right[4] >= 260)


def _companion_star(image, centre):
    """The already scored front ram carries a large star just left of its head."""
    from tasks.explore.minigames.cloud_storm import _stars

    x, y = centre
    stars = [(u, v) for u, v, w in _stars(image)
             if 19 <= w <= 26 and 52 <= x - u <= 76 and 35 <= y - v <= 58]
    return stars[0] if len(stars) == 1 else None


def _bodies(image, *, storm=None, lightning=None, rolling=None):
    """The small cloud floats above a violet shadow. The nearer one wears a blue ribbon."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    view = image[236:461, 106:1188]
    r, g, b = cv2.split(view)
    low, high = cv2.min(cv2.min(r, g), b), cv2.max(cv2.max(r, g), b)
    wool = ((low > 134) & (cv2.subtract(high, low) < 53)).astype(np.uint8)
    wool = cv2.morphologyEx(wool, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    _, _, stats, centres = cv2.connectedComponentsWithStats(wool)
    near, far = [], []
    ribbon, detached = [], []
    split_ends, low_cloud = [], []
    ribbons, shadows = [], []
    for (x, y, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
        if not (60 <= w <= 200 and 50 <= h <= 125 and .37 <= area/(w*h) <= .84):
            continue
        x, y = x + 106, y + 236
        centre = round(cx) + 106, round(cy) + 236
        if not 301 <= centre[1] <= 375 or not 245 <= centre[0] <= 1055:
            continue
        r, g, b = cv2.split(image[y:y+h+14, x:x+w].astype(np.int16))
        violet = ((b - r >= 18) & (b - g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
        shapes = cv2.connectedComponentsWithStats(violet)[2][1:].tolist()
        if rolling is not None:
            from tasks.explore.minigames.cloud_violet import lower_shadow, tassel

            if (260 <= centre[0] <= 445 and 316 <= centre[1] <= 345 and 132 <= w <= 172
                    and 93 <= h <= 111 and 7200 <= area <= 10200 and tassel(shapes, w, h)):
                ribbons.append(centre)
            if (575 <= centre[0] <= 706 and 301 <= centre[1] <= 324 and 78 <= w <= 114
                    and 56 <= h <= 71 and 3100 <= area <= 4700 and lower_shadow(image, centre, shapes, w, h)):
                shadows.append(centre)
        if storm is not None:
            # 18:39:54. The far sheep was clear of the lightning,
            # while the nearer ribbon split into two separate ends.
            if (290 <= centre[0] <= 455 and 320 <= centre[1] <= 349
                    and 96 <= w <= 182 and 94 <= h <= 118 and 6900 <= area <= 11000):
                whole = [n for u, v, wd, ht, n in shapes if .31*w <= u <= .75*w and .60*h <= v <= .98*h
                         and 5 <= wd <= 22 and 14 <= ht <= 40 and 45 <= n <= 240]
                ends = [n for u, v, wd, ht, n in shapes if .38*w <= u <= .73*w and .75*h <= v <= .99*h
                        and 6 <= wd <= 16 and 6 <= ht <= 14 and 35 <= n <= 115]
                if len(whole) == 1 or (not whole and len(ends) == 2 and sum(ends) >= 80):
                    ribbon.append((centre, bool(whole)))
                if lightning is not None and not whole and w <= 122 and 94 <= h <= 104:
                    # 19:34:43. The ribbon breaks into two separated
                    # ends while the cloud under the far ram brightens.
                    parts = sorted((u, v) for u, v, wd, ht, n in shapes
                                   if .45*w <= u <= .80*w and .84*h <= v <= h
                                   and 6 <= wd <= 17 and 9 <= ht <= 14 and 48 <= n <= 115)
                    if (len(parts) == 2 and 17 <= parts[1][0] - parts[0][0] <= 30
                            and abs(parts[0][1] - parts[1][1]) <= 10):
                        split_ends.append(centre)
            if (610 <= centre[0] <= 710 and 301 <= centre[1] <= 321
                    and 72 <= w <= 115 and 57 <= h <= 75 and 3000 <= area <= 5200
                    and _forked_shadow(image, centre)):
                detached.append(centre)
            elif (lightning is not None and 610 <= centre[0] <= 680 and 303 <= centre[1] <= 321
                  and 78 <= w <= 109 and 55 <= h <= 71 and 3100 <= area <= 4500
                  and any(.61*w <= wd <= w and 15 <= ht <= 32 and 380 <= n <= 580 and v >= .7*h
                          for u, v, wd, ht, n in shapes) and _low_shadow(image, centre)):
                low_cloud.append(centre)
        if 125 <= w <= 192 and 94 <= h <= 124 and 7300 <= area <= 16000:
            if any(5 <= wd <= 22 and 14 <= ht <= 40 and 45 <= n <= 240
                   and .32*w < u < .79*w and .55*h < v <= h
                   for u, v, wd, ht, n in shapes):
                near.append(centre)
        elif 78 <= w <= 161 and 54 <= h <= 81 and 3150 <= area <= 6700:
            solid = any(wd >= .61*w and 10 <= ht <= 44 and n >= 500 and v >= .52*h
                        for u, v, wd, ht, n in shapes)
            # At 16:46:02 the nearer ribbon remained visible. Under the
            # farther animal two separate fragments met in the lower cloud.
            pieces = [(u, wd) for u, v, wd, ht, n in shapes
                      if wd >= 18 and 10 <= ht <= 32 and n >= 200 and v >= .63*h]
            split = (len(pieces) == 2 and max(u + wd for u, wd in pieces) - min(u for u, _ in pieces) >= .7*w
                     and sum(wd for _, wd in pieces) >= .53*w and _low_shadow(image, centre))
            if solid or split:
                far.append(centre)
    if (storm is not None and len(ribbon) == len(detached) == 1
            and all(a == ribbon[0][0] for a in near) and all(b == detached[0] for b in far)):
        a, whole = ribbon[0]
        b = detached[0]
        if 245 <= b[0] - a[0] <= 320 and 12 <= a[1] - b[1] <= 35:
            storm.append(((a, b), whole))
    if (lightning is not None and len(split_ends) == len(low_cloud) == 1
            and not near and not far and not detached and not ribbon):
        a, b = split_ends[0], low_cloud[0]
        if 248 <= b[0] - a[0] <= 287 and 8 <= a[1] - b[1] <= 22:
            lightning.append((a, b))
    if (rolling is not None and len(ribbons) == len(shadows) == 1
            and all(a == ribbons[0] for a in near) and all(b == shadows[0] for b in far)
            and 253 <= shadows[0][0] - ribbons[0][0] <= 315 and 8 <= ribbons[0][1] - shadows[0][1] <= 23):
        rolling.append((ribbons[0], shadows[0]))
    if len(near) != 1 or len(far) != 1:
        return None
    first, second = near[0], far[0]
    if not (134 <= second[0] - first[0] <= 292 and 11 <= first[1] - second[1] <= 46):
        return None
    return first, second


class OpeningPair:
    """Two unsynchronised leftward speeds. Lead each animal independently from a fresh pair of frames."""

    def __init__(self):
        self.previous = None
        self.landing = None
        self.rolling = None
        self.used = set()

    def reset(self):
        self.previous = self.landing = self.rolling = None

    def observe(self, image, now, tap, observe_only, *, first=False, second=False):
        from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _bank_star, _crowded

        old, self.previous = self.previous, None
        landing, self.landing = self.landing, None
        prior, self.rolling = self.rolling, None
        if game_lang() != 'cn' or len(self.used) == 2:
            return tap
        if first and _jumping(image, tap):
            return None
        if first and not tap:
            view = _landing(image)
            if view:
                self.landing = now, view
                if landing and not observe_only:
                    point = _lead(image, landing[1], view, now - landing[0])
                    if point:
                        return point
        storm, lightning = [], []
        rolling = [] if second and not first and 1 not in self.used else None
        pair = _bodies(image, storm=storm, lightning=lightning if old and old[4] else None, rolling=rolling)
        if rolling:
            from tasks.explore.minigames.cloud_violet import violet_lead

            near, far = rolling[0]
            if tap and math.dist(tap, far) <= 98.:
                self.used.add(1)
            elif tap and math.dist(tap, near) <= 98.:
                self.used.add(0)
            cloud = Cloud(*far, 24, .9)
            if not (_already_counted(image, cloud) or _bank_star(image, cloud) or _crowded(image, cloud, far)):
                self.rolling = now, near, far
                if prior and not tap and not observe_only and not pair and not storm and not lightning:
                    point = violet_lead(image, prior, self.rolling)
                    if point:
                        self.used.add(1)
                        return point
        shadow_only = not pair and bool(storm)
        if shadow_only:
            pair = storm[0][0]
        if lightning:
            pair = lightning[0]
            shadow_only = True
        if not pair:
            return tap
        clouds = [Cloud(*point, size, .9) for point, size in zip(pair, (39, 24))]
        safe = [not _already_counted(image, cloud) and not _crowded(image, cloud, cloud[:2]) for cloud in clouds]
        if shadow_only:
            safe[0] = False
            safe[1] = safe[1] and not _bank_star(image, clouds[1])
        intact = bool(storm and storm[0][1] and storm[0][0] == pair)
        anchor = (_companion_star(image, pair[0]) if intact and safe[1]
                  and not _bank_star(image, clouds[1]) else None)
        self.previous = now, pair, safe, not shadow_only or intact, anchor
        if tap:
            for i, p in enumerate(pair):
                if math.dist(p, tap) < 98.:
                    self.used.add(i)
            return tap
        if not old or observe_only:
            return None
        if shadow_only and not old[3]:
            return None
        dt = now - old[0]
        dx = [p[0] - q[0] for p, q in zip(pair, old[1])]
        dy = [p[1] - q[1] for p, q in zip(pair, old[1])]
        if (not .19 <= dt <= 1.05 or not -185. <= dx[0] / dt <= -47. or not -135. <= dx[1] / dt <= -31.
                or not -70 <= dx[0] - dx[1] <= 12 or max(map(abs, dy)) > 19):
            return None
        if lightning:
            star = _companion_star(image, pair[0])
            if (not star or abs(star[1] - old[4][1]) > 9 or not -160. <= (star[0] - old[4][0])/dt <= -42.
                    or any(abs(shift - (star[0] - old[4][0])) > 12 for shift in dx)):
                return None
        for i, cloud in enumerate(clouds):
            if i in self.used or not old[2][i] or not safe[i]:
                continue
            point = cloud.x + round(max(-72. if i == 0 else -52., .49 * dx[i]/dt)), cloud.y
            if _crowded(image, cloud, point):
                continue
            self.used.add(i)
            return point
        return None
