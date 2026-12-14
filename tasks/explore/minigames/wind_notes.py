"""Verify the chime at the player's feet and the next unplayed flower together on PL10114."""
import math
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Chime:
    bloom: tuple
    next_plant: tuple
    notes: tuple
    occluded: bool = False

    def follows(self, previous):
        if (self.occluded != previous.occluded or math.dist(self.bloom, previous.bloom) > 18.
                or math.dist(self.next_plant, previous.next_plant) > 8.):
            return False
        if self.occluded:
            # At 13:35:16 the next pair of notes rose 24 and 40 px.
            # Neither one static note nor a second encoding can qualify.
            return (math.dist(self.bloom, previous.bloom) <= 5.
                    and all(abs(x-u) <= 23 and 11 <= v-y <= 57
                            for (x, y), (u, v) in zip(self.notes, previous.notes)))
        # A second encoding of the same view cannot prove that the notes rose.
        return any(all(math.dist(p, q) >= 8. for q in previous.notes) for p in self.notes)


def _components(mask):
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    for x, y, w, h, area in stats[1:].tolist():
        yield x + w // 2, y + h // 2, w, h, area


def paired_notes(image, expected_x, index):
    """Track a rising pair when one more note is still above the previous flower."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8
            or index not in (1, 2) or not (575 <= expected_x <= 625 if index == 1 else 716 <= expected_x <= 756)):
        return None
    r, g, b = cv2.split(image[142:500, 240:1020].astype(np.int16))
    leaf = (g-r >= 46) & (b-r >= 11) & (g-b >= 23) & (g >= 92) & (b < 149)
    bud = (b-g >= 8) & (b-r >= 5) & (abs(r-g) < 26) & (r > 135) & (b > 152)
    blue = (b-r >= 45) & (b-g >= 24) & (b >= 178) & (r >= 80) & (g >= 110)
    foliage = cv2.morphologyEx(leaf.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    blades, far = [], []
    for x, y, w, h, area in _components(foliage):
        u, v = x + 240, y + 142
        if (abs(u - expected_x) <= 23 and 265 <= v <= 308 and 18 <= w <= 36 and 20 <= h <= 46
                and 210 <= area <= 700 and .31 <= area/(w*h) <= .74
                and 24 <= bud[y-h//2-20:y, x-w//2-24:x+w//2+24].sum() <= 150):
            far.append((u, v))
        if not (15 <= w <= 50 and 38 <= h <= 76 and 310 <= area <= 1090 and .24 <= area/(w*h) <= .74):
            continue
        if index == 1 and 580 <= u <= 710 and 410 <= v <= 460:
            blades.append((u, v))
        if index == 2 and 660 <= u <= 720 and 450 <= v <= 487:
            blades.append((u, v))
    if len(blades) != 2 or len(far) != 1:
        return None
    (left, top), (right, bottom) = sorted(blades)
    if not (abs(top-bottom) <= 25 and (70 <= right-left <= 99 if index == 1 else 26 <= right-left <= 43)):
        return None
    mid = left if index == 1 else (left+right)//2
    notes = sorted(((u+240, v+142) for u, v, w, h, area in _components(blue)
                    if 5 <= w <= 33 and 6 <= h <= 40 and 34 <= area <= 430
                    and abs(u+240-mid) <= 29 and 264 <= v+142 <= 395), key=lambda q: q[1])
    if len(notes) not in (2, 3) or any(math.dist(n, far[0]) < 22 for n in notes):
        return None
    return Chime(((left+right)//2, (top+bottom)//2), far[0], tuple(notes), occluded=True)


def rose_together(last, current):
    """Require two distinct notes moving upwards at comparable speed on consecutive views."""
    if (not last or not current or math.dist(last.bloom, current.bloom) > 4.
            or math.dist(last.next_plant, current.next_plant) > 6.):
        return False
    # Three fixed notes at regular heights can otherwise mimic two
    # rising ones. A small change in JPEG edges is not movement.
    if any(math.dist(a, b) <= 6. for a in last.notes for b in current.notes):
        return False
    for i, (x, y) in enumerate(last.notes):
        for j, (u, v) in enumerate(current.notes):
            if not (abs(x-u) <= 11 and 14 <= y-v <= 55):
                continue
            for a, b in last.notes[i+1:]:
                for c, d in current.notes[j+1:]:
                    if (abs(a-c) <= 11 and 14 <= b-d <= 55 and 14 <= b-y <= 100 and 14 <= d-v <= 100
                            and abs((y-v)-(b-d)) <= 11 and abs((x-u)-(a-c)) <= 9):
                        return True
    return False


def played_and_next(image, expected_x):
    """Return one nearby glowing bloom with notes and a separate flower at the projected bearing."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or not 360 <= expected_x <= 920:
        return None
    r, g, b = cv2.split(image[142:470, 240:1020].astype(np.int16))
    leaf = (g - r >= 46) & (b - r >= 11) & (g - b >= 23) & (g >= 92) & (b < 149)
    bud = (b - g >= 8) & (b - r >= 5) & (abs(r - g) < 26) & (r > 135) & (b > 152)
    glow = (b - r >= 60) & (b - g >= 37) & (g >= 122) & (b >= 185)
    music = (b - r >= 19) & (b - g >= 22) & (b >= 216) & (r >= 133) & (g >= 139)
    notes = [(x, y) for x, y, w, h, area in _components(music)
             if 5 <= w <= 27 and 6 <= h <= 35 and 18 <= area <= 380]
    if len(notes) < 2:
        return None
    foliage = cv2.morphologyEx(leaf.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    active, plants = [], []
    for x, y, w, h, area in _components(foliage):
        if not (13 <= w <= 86 and 19 <= h <= 110 and area >= 165 and area >= .25 * w * h):
            continue
        u, v = x + 240, y + 142
        if not 360 <= u <= 955:
            continue
        head = np.s_[max(0, y-h//2-20):y, x-w//2-24:x+w//2+24]
        around = np.s_[max(0, y-h//2-50):y+10, x-w//2-32:x+w//2+32]
        buds = np.count_nonzero(bud[head])
        light = np.count_nonzero(glow[around])
        if (500 <= u <= 780 and 375 <= v <= 454 and w >= 28 and h >= 35 and area >= 560
                and buds >= 170 and light >= 300 and np.count_nonzero(music[around]) >= 260):
            rising = [(i, j) for i, j in notes if abs(i - x) <= 110 and y - 158 <= j <= y - 64]
            if len(rising) >= 2:
                active.append(((u, v), rising))
        elif (abs(u - expected_x) <= 48 and 188 <= v <= 356 and w <= 52 and h <= 66
              and buds >= 14 and light <= 170):
            plants.append((u, v))
    if not active or len(plants) != 1:
        return None
    # One plant can have two disconnected leaves. Reject a second source of music.
    if any(math.dist(a[0], b[0]) > 66. for a in active for b in active):
        return None
    centre = tuple(sum(p[0][i] for p in active) / len(active) for i in range(2))
    return Chime(centre, plants[0], tuple(sorted({p for _, group in active for p in group})))


def hidden_bloom(image, expected_x):
    """PL10114 at 338°. Only the first leaf is visible to the left of the player."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8
            or not 735 <= expected_x <= 780):
        return None
    r, g, b = cv2.split(image[225:470, 515:862].astype(np.int16))
    leaf = (g-r >= 46) & (b-r >= 11) & (g-b >= 23) & (g >= 92) & (b < 149)
    bud = (b-g >= 8) & (b-r >= 5) & (abs(r-g) < 26) & (r > 135) & (b > 152)
    foliage = cv2.morphologyEx(leaf.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    close, far = [], []
    for x, y, w, h, area in _components(foliage):
        u, v = x + 515, y + 225
        if 564 <= u <= 630 and 405 <= v <= 445 and 11 <= w <= 19 and 40 <= h <= 55 and 340 <= area <= 495:
            close.append((u, v))
        if (abs(u - expected_x) <= 37 and 278 <= v <= 319 and 20 <= w <= 35 and 22 <= h <= 37
                and 285 <= area <= 545 and 20 <= bud[y-h//2-20:y, x-w//2-24:x+w//2+24].sum() <= 105):
            far.append((u, v))
    if len(close) != 1 or len(far) != 1 or not 151 <= far[0][0] - close[0][0] <= 191:
        return None
    blue = (b-r >= 45) & (b-g >= 24) & (b >= 178) & (r >= 80) & (g >= 110)
    notes = sorted((x+515, y+225) for x, y, w, h, area in _components(blue)
                   if 5 <= w <= 27 and 6 <= h <= 35 and 24 <= area <= 335
                   and 60 <= x+515-close[0][0] <= 145 and 67 <= close[0][1]-(y+225) <= 164)
    if (len(notes) != 2 or not 9 <= notes[1][0]-notes[0][0] <= 33
            or abs(notes[0][1]-notes[1][1]) > 33 or far[0][0]-notes[1][0] < 30):
        return None
    return Chime(close[0], far[0], tuple(notes), occluded=True)


def between_leaves(image, expected_x):
    """Look for two rising notes beside the player when the near flower straddles the avatar."""
    if (getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8
            or not 360 <= expected_x <= 920):
        return None
    r, g, b = cv2.split(image[142:470, 240:1020].astype(np.int16))
    leaf = (g-r >= 46) & (b-r >= 11) & (g-b >= 23) & (g >= 92) & (b < 149)
    bud = (b-g >= 8) & (b-r >= 5) & (abs(r-g) < 26) & (r > 135) & (b > 152)
    foliage = cv2.morphologyEx(leaf.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    blades, far = [], []
    for x, y, w, h, area in _components(foliage):
        u, v = x + 240, y + 142
        if (553 <= u <= 731 and 406 <= v <= 452 and 15 <= w <= 36 and 36 <= h <= 65
                and 285 <= area <= 770 and .24 <= area/(w*h) <= .74):
            blades.append((u, v))
        elif (abs(u - expected_x) <= 38 and 210 <= v <= 347 and 14 <= w <= 44 and 19 <= h <= 47
              and 182 <= area <= 625 and 18 <= bud[y-h//2-20:y, x-w//2-24:x+w//2+24].sum() <= 124):
            far.append((u, v))
    if len(blades) != 2 or len(far) != 1:
        return None
    (left, top), (right, bottom) = sorted(blades)
    if not (left < 623 and right > 657 and 67 <= right-left <= 107 and abs(top-bottom) <= 21):
        return None
    # 20:24:04–05: the two notes moved up by 24 and 38 pixels.
    # Require both to be distinct from the buds, on the same side of the avatar.
    blue = (b-r >= 45) & (b-g >= 24) & (b >= 178) & (r >= 80) & (g >= 110)
    notes = sorted(((x+240, y+142) for x, y, w, h, area in _components(blue)
                    if 5 <= w <= 33 and 6 <= h <= 40 and 34 <= area <= 430
                    and left-26 <= x+240 <= right+26 and 250 <= y+142 <= 398), key=lambda q: q[1])
    if len(notes) != 2:
        return None
    (a, v), (b, z) = notes
    if (not 24 <= z-v <= 103 or abs(a-b) > 24 or (a-640)*(b-640) <= 0
            or min(math.dist(n, far[0]) for n in notes) < 19):
        return None
    return Chime(((left+right)//2, (top+bottom)//2), far[0], tuple(notes), occluded=True)
