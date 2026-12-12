"""Recognise the build challenge and its three separate chest ticks before making a choice."""
import math
import time

import cv2
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_CHECKED, MG_DRAWER_START, MG_TOTEM_TITLE
from assets.explore.totem.asset import MG_TOTEM_CHECK, MG_TOTEM_END, MG_TOTEM_PAUSED, MG_TOTEM_PLACE
from module.device.control import TouchBuilder
from module.ocr.ocr import Ocr
from tasks.map.world.world import FAILED


def checked_rewards(ui):
    if ui.is_in_main() or ui.appear(POPUP_CONFIRM):
        return None
    if not ui.appear(MG_TOTEM_TITLE) or not ui.appear(MG_DRAWER_START):
        return None
    rows = ui.match_multi(MG_DRAWER_CHECKED, search=(820, 282, 866, 406))
    tiers = []
    for row in rows:
        x, y = row.area[:2]
        index = round((y - 308) / 32)
        if (index not in (0, 1, 2) or index in tiers or abs(x - 835) > 4
                or abs(y - 308 - index * 32) > 4):
            return None
        tiers.append(index)
    return tuple(sorted(tiers))


def inspect_totem(ui):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=7.):
        if ui.appear(POPUP_CONFIRM):
            return None
        tiers = checked_rewards(ui)
        if tiers is not None and tiers == previous:
            return tiers
        previous = tiers
    return None


OCR_STACK_CURRENT = Ocr((1097, 79, 1152, 140), name='OCR_STACK_CURRENT')
OCR_STACK_MAX = Ocr((1180, 82, 1247, 136), name='OCR_STACK_MAX')


def running(ui):
    return not ui.appear(POPUP_CONFIRM) and ui.appear(MG_TOTEM_CHECK) and ui.appear(MG_TOTEM_PLACE)


def close_paused_challenge(ui):
    """The same explicit pause screen appears in the stack, link and cloud challenges."""
    if ui.appear(POPUP_CONFIRM) or not ui.appear(MG_TOTEM_PAUSED) or not ui.appear(MG_TOTEM_END):
        return False
    return ui.appear_then_click(MG_TOTEM_END, interval=2.)


def carrier(image):
    """Follow the gold bird's head above the sculpture, independent of the wing animation."""
    hsv = cv2.cvtColor(image[:380, 280:1000], cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, (9, 66, 163), (29, 185, 255))
    _, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    hits = []
    for (x, y), (_, _, w, h, area) in zip(centres[1:], stats[1:].tolist()):
        if not (16 <= w <= 29 and 28 <= h <= 43 and 435 <= area <= 720 and 25 <= y <= 210):
            continue
        x, y = round(x) + 280, round(y)
        if not 426 <= x <= 870:
            continue
        # The bird is directly on a dark statue. Bright specks or a label alone do not qualify.
        below = image[y + 28:y + 97, x - 20:x + 20]
        if (below.max(axis=2) < 110).mean() > .40:
            hits.append((x, y))
    return hits[0] if len(hits) == 1 else None


def crossing_delay(previous, sample, lag):
    """Use both coordinates of the figure-eight trajectory to distinguish opposite passes."""
    if previous is None:
        return None
    t0, x0, _ = previous
    t, x, y = sample
    dt = t - t0
    if not .09 <= dt <= .95 or not .0 <= lag <= 1.05:
        return None
    # PL10220 swings from x=457 to x=832 in about 1.95 seconds. At the same
    # horizontal position the bird travels out on the high arc and back on the low arc.
    offset = x - 645
    if not 45 <= abs(offset) <= 205 or abs(x - x0) < 8:
        return None
    if abs(offset) >= 173:
        # Near the turn, horizontal speed is close to zero. Use the bird's
        # downward motion, e.g. (788,64) -> (840,124) on the first PL10220 block.
        if y - previous[2] < 12:
            return None
        phase = math.asin(max(-1., min(1., (y - 115.) / 65.))) / 2.
        angle = math.pi / 2 - phase
    elif y >= 112 and offset * (x - x0) < 0:
        angle = math.asin(abs(offset) / 188.)
    else:
        return None
    # Account for the measured age of this frame and the forward carry of a falling block.
    delay = angle * 3.9 / (2 * math.pi) - lag
    return max(0., delay) if -.045 <= delay <= .52 else None


def stack_count(ui, total):
    # Crop inside the right-hand bevel. At x=1158 the first '01' read as '011'.
    text = OCR_STACK_CURRENT.ocr_single_line(ui.device.image).strip()
    if not text.isdecimal() or len(text) > 2 or int(text) > total:
        return None
    if OCR_STACK_MAX.ocr_single_line(ui.device.image).strip() != str(total):
        return None
    return int(text)


def play_totem(ui, spec):
    """Place a block only after the previous drop has advanced the visible counter."""
    from tasks.explore.minigames.kibo_link import _result
    from assets.explore.asset import MG_LINK_RESULT_EXIT, MG_LINK_RESULT_HEADER

    total = int(spec.parsed_params().get('TargetMaxCount', 0))
    if not 1 <= total <= 20:
        return FAILED
    count = 0
    ready = False
    last_count = None
    previous = None
    frame_start = time.monotonic()
    ui.device.screenshot_interval_set(.10)
    try:
        for _ in ui.loop(skip_first=False, timeout=total * 10 + 20):
            now = time.monotonic()
            interval = now - frame_start
            frame_start = now
            if ui.appear(POPUP_CONFIRM) or ui.is_in_main():
                return FAILED
            if ui.appear(MG_LINK_RESULT_HEADER) and ui.appear(MG_LINK_RESULT_EXIT):
                if count < (spec.target_3star_score or total) - 1:
                    return FAILED
                return _result(ui, spec, 0., 0)
            if not running(ui):
                previous = last_count = None
                if ui.handle_guide_card(interval=1.):
                    frame_start = time.monotonic()
                continue
            if not ready:
                seen = stack_count(ui, total)
                if seen == last_count == count:
                    if count == total:
                        continue
                    ready = True
                    logger.info(f'T16 pl={spec.id}: verified {count}/{total} on the stack HUD')
                    ui.device.stuck_record_clear()
                last_count = seen
                frame_start = time.monotonic()
                continue
            point = carrier(ui.device.image)
            if point is None or interval > .95:
                previous = None
                continue
            sample = (now - interval / 2, *point)
            # At the old .20s lead the head was still at x=624 at release, yet
            # the block landed at x=498 on a 647px base. Allow the extra 126px
            # of flight at the measured 315px/s horizontal speed.
            delay = crossing_delay(previous, sample, min(.42, interval / 2) + .60)
            previous = sample
            if delay is None:
                continue
            logger.info(f'T16 pl={spec.id}: carrier {point}, interval={interval:.3f}s delay={delay:.3f}s')
            press = TouchBuilder(ui.device)
            if delay:
                press.wait(round(1000 * delay))
            press.down(1039, 531).commit().wait(45).up().commit().send()
            count += 1
            previous = last_count = None
            ready = False
            frame_start = time.monotonic()
    finally:
        ui.device.screenshot_interval_set()
    return FAILED
