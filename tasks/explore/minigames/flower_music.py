"""Synchronise 花灵演奏 to the live note stream, then schedule short, verified groups of touches."""

from __future__ import annotations

import cv2
import numpy as np

from assets.explore.asset import MG_MUSIC_BLUE, MG_MUSIC_PINK
from module.device.control import TouchBuilder

# PL20357: the staff waves vertically but its grey judgement circle stays at x=515.
# During the opening measure the note heads travel 261/284 px in 389/435 ms.
HIT_X = 515
SCROLL_SPEED = 660.0
BLUE_BUTTON = (198, 622)
PINK_BUTTON = (1076, 622)


def controls_visible(ui):
    return ui.appear(MG_MUSIC_BLUE) and ui.appear(MG_MUSIC_PINK)


def note_heads(image):
    """Read blue/pink/dual notes, ignoring the small legend below the moving staff."""
    staff = cv2.cvtColor(image[290:390, 460:1240], cv2.COLOR_RGB2HSV)
    heads = []
    for kind, (lo, hi) in enumerate(((88, 114), (145, 176), (115, 144)), start=1):
        mask = cv2.inRange(staff, (lo, 42, 188), (hi, 255, 255))
        _, _, stats, centres = cv2.connectedComponentsWithStats(mask)
        for (x, _, w, h, area), (cx, cy) in zip(stats[1:].tolist(), centres[1:]):
            if not (42 <= w and 42 <= h <= 64 and area >= 850 and 307 <= cy + 290 <= 368):
                continue
            # A sustained note has an attached translucent tail. The leading circle
            # is still ~56 px wide. Never use the centre of its whole coloured bar.
            head = x + 28 if w > 68 else cx
            heads.append((kind, 460 + float(head)))
    return sorted(heads, key=lambda hit: hit[1])


def predict_crossing(samples):
    """Two captures are often all that arrive before the first note has already passed."""
    if len(samples) < 2:
        return None
    (t0, x0), (t1, x1) = samples[-2:]
    if not (0.055 <= t1 - t0 <= 0.9 and x0 > x1 >= HIT_X - 35):
        return None
    # A new note appears on the right while its predecessor disappears on the left.
    # Require consistent estimates of both the velocity and the actual crossing.
    speed = (x0 - x1) / (t1 - t0)
    if not 400 <= speed <= 950:
        return None
    first = t0 + (x0 - HIT_X) / SCROLL_SPEED
    second = t1 + (x1 - HIT_X) / SCROLL_SPEED
    if abs(second - first) <= 0.14:
        return (first + second) / 2
    return None


def adjust_origin(origin, captured, heads, notes):
    """Correct small phase drift from the next visible note, never jump a whole beat."""
    offsets = []
    for kind, x in heads:
        if x < HIT_X or x > 1130:
            continue
        crossing = captured + (x - HIT_X) / SCROLL_SPEED
        candidates = [crossing - hit for hit, typ, _ in notes if typ == kind and abs(crossing - origin - hit) < 0.18]
        if len(candidates) == 1:
            offsets.append(candidates[0] - origin)
    if offsets:
        origin += float(np.clip(np.median(offsets) * 0.35, -0.035, 0.035))
    return origin


def play_due(device, chords, index, elapsed):
    """Batch dense groups on the touch clock. Never compress overdue events into a burst."""
    while index < len(chords) and chords[index][0] < elapsed - 0.10:
        index += 1
    if index == len(chords) or chords[index][0] > elapsed + 0.65:
        return index
    touch = TouchBuilder(device, contact=0)
    # The 115 BPM chart includes a 261 ms blue/pink pair and long notes separated by
    # 261 ms. After a hold, do not request a slow screenshot in such a narrow gap.
    horizon = chords[index][0] + 2.25
    cursor = round(elapsed * 1000)
    while index < len(chords) and chords[index][0] <= horizon:
        when, left, right, duration = chords[index]
        wait = max(0, round(when * 1000) - cursor)
        if wait:
            touch.wait(wait)
        hold = max(50, round(duration * 1000))
        if left:
            touch.down(*BLUE_BUTTON)
        if right:
            touch.down(*PINK_BUTTON, contact=1 if left else 0)
        touch.commit().wait(hold)
        if left:
            touch.up()
        if right:
            touch.up(contact=1 if left else 0)
        touch.commit()
        cursor += wait + hold
        index += 1
        if index < len(chords) and chords[index][0] - cursor / 1000 > 0.6:
            break
    device.stuck_record_clear()
    touch.send()
    return index
