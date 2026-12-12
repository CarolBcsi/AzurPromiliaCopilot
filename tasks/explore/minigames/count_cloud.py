"""数浮云. PL20403 starts through Guagua's conversation. The other three boards have no NPC."""
import math
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import (
    MG_CLOUD_COUNTER,
    MG_CLOUD_HORN,
    MG_CLOUD_MUZZLE,
    MG_CLOUD_PAUSED,
    MG_CLOUD_PROFILE,
    MG_CLOUD_RESUME,
    MG_CLOUD_RUNNING,
    MG_DRAWER_GOLD,
    MG_DRAWER_SILVER,
    MG_DRAWER_START,
    MG_LINK_RESULT_EXIT,
    MG_LINK_RESULT_HEADER,
    MG_LINK_RESULT_THREE,
)
from assets.story.asset import STORY_AUTO, STORY_HIDE, STORY_SKIP
from module.base.button import ClickButton, get_button
from module.ocr.ocr import Ocr
from tasks.map.world.world import FAILED

# The speaker name moves above or below the choice area as the dialogue advances.
OCR_CLOUD_LINE = Ocr((260, 501, 1030, 636), name='OCR_CLOUD_LINE')
OCR_CLOUD_CHOICES = Ocr((780, 180, 1250, 491), name='OCR_CLOUD_CHOICES')
OCR_CLOUD_WAVE = Ocr((583, 638, 706, 695), name='OCR_CLOUD_WAVE')


class Cloud(NamedTuple):
    x: int
    y: int
    size: int
    confidence: float


@lru_cache(maxsize=1)
def _features():
    """Frontal mask and two views of the curled horn. The rail changes their apparent sizes."""
    examples = []
    for asset, widths, threshold in (
        (MG_CLOUD_MUZZLE, (9, 12, 16, 20), .78),
        (MG_CLOUD_HORN, (11, 14, 18, 23, 29), .73),
        (MG_CLOUD_PROFILE, (10, 14, 18), .80),
    ):
        source = cv2.cvtColor(get_button(asset).templates[0].image, cv2.COLOR_RGB2GRAY)
        for width in widths:
            height = round(width * source.shape[0] / source.shape[1])
            small = cv2.resize(source, (width, height), interpolation=cv2.INTER_AREA)
            examples.append((asset, small, threshold))
            if asset != MG_CLOUD_MUZZLE:
                examples.append((asset, cv2.flip(small, 1), threshold))
    return examples


def _faces(image, wool):
    """Find a dark muzzle or a coiled horn within a region of pink fleece."""
    regions = cv2.morphologyEx(wool[144:580], cv2.MORPH_CLOSE, np.ones((6, 6), np.uint8))
    regions = cv2.morphologyEx(regions, cv2.MORPH_OPEN, np.ones((4, 4), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(regions)
    gray = cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), (640, 360), interpolation=cv2.INTER_AREA)
    for x, y, w, h, area in stats[1:].tolist():
        y += 144
        if not (370 < area < 28000 and 18 <= w <= 290 and 16 <= h <= 175 and y + h >= 205):
            continue
        if w < .55 * h or area < .21 * w * h:
            continue
        # A horn can lie just outside a wool patch, or on one of two overlapping sheep.
        left, top = max(0, x // 2 - 10), y // 2 - 10
        patch = gray[top:(y + h) // 2 + 10, left:(x + w) // 2 + 10]
        for asset, template, threshold in _features():
            height, width = template.shape
            if width > min(patch.shape[1], h * .55) or height > patch.shape[0]:
                continue
            matches = cv2.matchTemplate(patch, template, cv2.TM_CCOEFF_NORMED)
            _, score, _, (px, py) = cv2.minMaxLoc(matches)
            if score < threshold:
                continue
            cx, cy = 2 * (px + left) + width, 2 * (py + top) + height
            radius = round(width * (1.15 if asset == MG_CLOUD_HORN else 1.52))
            if not (radius < cx < 1280 - radius and 155 + radius <= cy <= 588 - radius):
                continue
            if wool[cy-radius:cy+radius, cx-radius:cx+radius].mean() < .23:
                continue
            # Pale castle walls and bales can correlate with small templates. Require
            # a dark centre for the face and real local contrast for both views.
            low, high = np.quantile(image[cy-radius:cy+radius, cx-radius:cx+radius, 1], [.08, .9])
            if high - low < 65 or high < 172:
                continue
            if asset == MG_CLOUD_MUZZLE and image[cy-3:cy+3, cx-4:cx+4, 1].min() > 90:
                continue
            yield Cloud(cx, cy, radius, score)
            # Keep looking through a merged flock, but skip redundant scales on a single face.
            if score >= .88 and w <= 1.65 * h and h < 90:
                break


def _backs(red, green, blue, wool):
    """PL20404 wave 2 faces away. The hanging violet feet sit at the base of a round fleece."""
    red, green, blue = red[186:587], green[186:587], blue[186:587]
    violet = ((cv2.subtract(blue, green) >= 13) & (cv2.subtract(blue, red) >= 4)
              & (green < 170) & (green > 52) & (red >= green) & (red > 70)).astype(np.uint8)
    violet = cv2.morphologyEx(violet, cv2.MORPH_CLOSE, np.ones((4, 3), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(violet)
    for x, y, w, h, area in stats[1:].tolist():
        y += 186
        if not (70 < x < 1210 and 195 <= y < 570 and 5 <= h <= 30 and w <= min(25, 2 * h) and area >= 8):
            continue
        best = None
        for radius in (17, 22, 29, 39):
            cy = y + h - round(.96 * radius)
            for dx in (0, -round(.45 * radius), round(.45 * radius)):
                cx = x + w // 2 + dx
                block = wool[cy-radius:cy+radius, cx-radius:cx+radius]
                score = float(block.mean())
                if score < .62 or (best and score <= best.confidence):
                    continue
                if wool[cy+radius+3:cy+radius+10, cx-radius:cx+radius].mean() > .2:
                    continue
                quadrants = block.reshape(2, radius, 2, radius).mean(axis=(1, 3))
                if (quadrants > .47).sum() >= 3:
                    best = Cloud(cx, cy, radius, score)
        if best:
            yield best


def cloud_targets(image) -> list[Cloud]:
    """Find 浮云 (220377). White 咩嗷仔, green-tinted balls and the progress mascot are distractors."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    red, green, blue = cv2.split(image)
    rg, gb = cv2.subtract(red, green), cv2.subtract(green, blue)
    wool = ((blue >= 130) & (green >= 140) & (rg >= 11) & (rg <= 38) & (gb <= 20)
            & (cv2.subtract(blue, green) < 10) & (rg + 1 >= gb)).astype(np.uint8)
    wool[:150] = wool[573:] = 0
    hits = [*_faces(image, wool), *_backs(red, green, blue, wool)]
    clouds = []
    for hit in sorted(hits, key=lambda a: -a.confidence):
        # A horn on the edge of a profile can be only a few pixels from a decoy.
        # Move the tap in towards the fleece, without joining two touching animals.
        x, y, radius, confidence = hit
        reach = min(x, 1280 - x, round(1.7 * radius))
        mass = cv2.moments(wool[y-reach:y+reach, x-reach:x+reach])
        if mass['m00']:
            x += round(.65 * (mass['m10'] / mass['m00'] - reach))
            y += round(.65 * (mass['m01'] / mass['m00'] - reach))
        if all(math.dist(c[:2], (x, y)) > max(c.size, radius, 18) * 2 for c in clouds):
            clouds.append(Cloud(x, y, radius, confidence))
    return clouds


@dataclass
class _Track:
    cloud: Cloud
    stamp: float
    velocity: tuple[float, float] = (0., 0.)
    tapped: bool = False

    def predict(self, seconds):
        return tuple(v + speed * seconds for v, speed in zip(self.cloud[:2], self.velocity))


class CloudTracker:
    """Track individuals across the moving camera. Each target needs two fresh observations."""

    def __init__(self):
        self.tracks = []
        self.last = None

    def pick(self, hits, now, tolerance, *, observe_only=False):
        # A tapped cloud can reappear after crossing a flock. Keep its identity briefly
        # through occlusion but never use a stale position for a new tap.
        pairs = []
        for i, track in enumerate(self.tracks):
            dt = now - track.stamp
            if not 0 < dt <= 1.25:
                continue
            predicted = track.predict(dt)
            for j, hit in enumerate(hits):
                distance = math.dist(predicted, hit[:2])
                if distance <= min(96, 22 + 140 * dt):
                    pairs.append((distance, i, j))

        used, assigned = set(), set()
        ready = []
        for _, i, j in sorted(pairs):
            if i in used or j in assigned:
                continue
            used.add(i)
            assigned.add(j)
            track = self.tracks[i]
            hit = hits[j]
            dt = now - track.stamp
            velocity = tuple((b - a) / dt for a, b in zip(track.cloud[:2], hit[:2]))
            # A large jump between camera shots must not turn a first sighting into a tap.
            if (not track.tapped and track.stamp == self.last and math.hypot(*velocity) <= 165
                    and max(hit.confidence, track.cloud.confidence) >= .74):
                ready.append(track)
            track.stamp, track.cloud, track.velocity = now, hit, velocity
        self.tracks = [t for t in self.tracks if now - t.stamp < 1.25]
        self.tracks.extend(_Track(hit, now) for j, hit in enumerate(hits) if j not in assigned)
        self.last = now
        if not ready or observe_only:
            return None
        target = max(ready, key=lambda t: t.cloud.confidence - math.hypot(*t.velocity) * .0005)
        target.tapped = True
        # Compensate a fraction of a frame, bounded by the fleece and half the client's
        # clickTolerancePixels. Never chase a predicted position into a neighbouring kibo.
        limit = min(tolerance / 2, target.cloud.size * .8)
        lead = min(.2, limit / max(1., math.hypot(*target.velocity)))
        return tuple(round(v) for v in target.predict(lead))


def _text(raw):
    return re.sub(r'[\s，,。.!！?？…]', '', raw or '')


def _trigger(ui, spec):
    from tasks.explore.minigames.runner import find_safe_interact_row

    start = spec.objects_by_tag('npc') or spec.objects_by_tag('board')
    if len(start) != 1 or start[0].spawner not in (6041161, 6043370):
        return False
    ui._mg_dismount()
    pos = spec.object_world_pos(start[0])
    if not ui._mg_move_to(spec.plane, pos, threshold=1.8, allow_fly=False, timeout=15.):
        return False
    for approach in range(2):
        if approach:
            # PL20406: the player had run beyond the board and was facing away.
            if not ui._mg_move_to(spec.plane, pos, threshold=1.2, allow_fly=False, speed='walk', timeout=6.):
                return False
            ui._mg_face_nearby(pos)
        previous = False
        for _ in ui.loop(skip_first=False, timeout=4.):
            if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
                return False
            row = find_safe_interact_row(ui.device.image, keywords=('数浮云',))
            valid = bool(row and row[0] == '数浮云')
            if previous and valid:
                ui.device.click(row[1])
                return True
            previous = valid
    return False


def _conversation(ui, accepted):
    """Return a known dialogue action, never a generic skip or an unknown choice."""
    from tasks.story.story import STORY_SCENE_LINE

    lines = [_text(r.ocr_text) for r in OCR_CLOUD_LINE.detect_and_ocr(ui.device.image)]
    # 20403, 90002802: the header 呱呱 and the sentence both start with 呱呱.
    # Remove only a discrete speaker label, preserving the subject of the sentence.
    line = ''.join(lines[1:] if len(lines) > 1 and lines[0] == '呱呱' else lines)
    # story_convenient 90002801..03. OCR can split the long third line.
    if not accepted and (line in ('呱呱你怎么了', '呱呱的头好晕呱')
                         or ('浮云们和其他奇波' in line and '数不清楚' in line)):
        return line, STORY_SCENE_LINE
    if not accepted and '帮呱呱数一下' in line and '几只浮云' in line:
        # 90002804 Option1 -> 90002805. Option2 declines the challenge.
        rows = OCR_CLOUD_CHOICES.detect_and_ocr(ui.device.image)
        replies = [r for r in rows if _text(r.ocr_text) == '帮助呱呱']
        if len(replies) == 1:
            return '帮助呱呱', replies[0].button
    if accepted and line == '谢谢你呱':
        return line, STORY_SCENE_LINE
    return None


def start_cloud_challenge(ui, spec):
    params = spec.parsed_params()
    if [params.get(f'kiboConfigId_{i}') for i in (1, 2, 3)] != ['220377', '-1', '-1']:
        return False
    if not params.get('waveTags') or any(not params.get(k, '').isdecimal()
                                        for k in ('tier1', 'tier3', 'clickTolerancePixels')):
        return False
    if not 0 < int(params['tier1']) < int(params['tier3']) or int(params['clickTolerancePixels']) <= 0:
        return False
    if not _trigger(ui, spec):
        return False
    previous = None
    accepted = False
    has_npc = bool(spec.objects_by_tag('npc'))
    for _ in ui.loop(skip_first=False, timeout=38.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return False
        if ui.is_in_main():
            previous = None
            continue
        if ui.appear(STORY_AUTO) or ui.appear(STORY_HIDE):
            if not has_npc or not ui.appear(STORY_SKIP):
                previous = None
                continue
            action = _conversation(ui, accepted)
            if action and action[0] == previous:
                if ui.click_interval(action[1], interval=1.5) and action[0] == '帮助呱呱':
                    accepted = True
                previous = None
            else:
                previous = action[0] if action else None
            continue
        previous = None
        if ui.handle_guide_card(interval=1.):
            continue
        if (ui.appear(MG_DRAWER_GOLD) and ui.appear(MG_DRAWER_SILVER)
                and ui.appear_then_click(MG_DRAWER_START, interval=2.)):
            logger.info(f'T41 pl={spec.id}: started from the medal drawer')
            return True
    return False


def _read_wave(ui, total):
    text = OCR_CLOUD_WAVE.ocr_single_line(ui.device.image).replace(' ', '')
    match = re.fullmatch(r'第([1-9])/([1-9])波', text)
    if match and int(match[2]) == total and int(match[1]) <= total:
        return int(match[1])
    return None


def _result_panel(image):
    """The common settlement and Kibo Link share the CHALLENGE art and exit door.

    Their button groups have different vertical anchors. Use the actual matched
    door's offset and leave the normal Kibo Link template offsets untouched.
    """
    header = get_button(MG_LINK_RESULT_HEADER).templates[0].match(image, search=(530, 135, 750, 260))
    if not header:
        return None
    door = get_button(MG_LINK_RESULT_EXIT).templates[0].match(image, search=(310, 450, 462, 650))
    if not door:
        return None
    star = get_button(MG_LINK_RESULT_THREE).templates[0].match(image, search=(680, 80, 805, 235))
    return door.button, bool(star)


def _count(ui, spec, total, gold, tolerance):
    from tasks.explore.minigames.solvers_extra import OCR_T41_SCORE

    tracker = CloudTracker()
    previous = None
    check_after = 0.
    wave = 0
    confirmed = False
    last_seen = None
    last_score = None
    score = 0
    taps = paused = 0
    start = time.monotonic()
    for _ in ui.loop(skip_first=False, timeout=24 + 16 * total):
        now = time.monotonic()
        if (last_seen is None and now - start > 24) or (last_seen is not None and now - last_seen > 10):
            return None
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return None
        if ui.appear(MG_CLOUD_PAUSED) and ui.appear(MG_CLOUD_RESUME):
            paused += 1
            if last_seen is not None and paused == 2:
                ui.click_interval(MG_CLOUD_RESUME, interval=2.)
            tracker.last = None
            previous = None
            confirmed = False
            continue
        paused = 0
        # The portrait is visible during 3-2-1. The door appears after START.
        if not (ui.appear(MG_CLOUD_COUNTER) and ui.appear(MG_CLOUD_RUNNING)):
            tracker.last = None
            previous = None
            confirmed = False
            if last_seen is None:
                ui.handle_guide_card(interval=1.)
                continue
            if ui.is_in_main() or _result_panel(ui.device.image):
                return wave, score, taps
            continue
        last_seen = now
        if not confirmed or now >= check_after:
            current = _read_wave(ui, total)
            raw = OCR_T41_SCORE.ocr_single_line(ui.device.image).strip()
            count = int(raw) if re.fullmatch(r'[0-9]{1,2}', raw) else None
            if current is None or current < wave or count is None:
                tracker.last = None
                confirmed = False
                continue
            if count == last_score:
                score = count
            last_score = count
            confirmed = current == wave
            if current > wave:
                wave = current
                ui.device.stuck_record_clear()
                logger.info(f'T41 pl={spec.id}: wave {wave}/{total}, count={count}, taps={taps}')
            check_after = time.monotonic() + 1.25
        if score >= gold or last_score >= gold:
            continue
        image = ui.device.image
        sample = image[150:573:8, ::8]
        if previous is not None and np.array_equal(sample, previous):
            continue
        previous = sample.copy()
        hits = cloud_targets(image)
        # OCR frames still aid motion tracking. Do not send an input based on a
        # position measured before a slow read of the moving scene.
        point = tracker.pick(hits, now, tolerance, observe_only=not confirmed or time.monotonic() - now >= .3)
        if point:
            x, y = point
            ui.device.click(ClickButton((x - 3, y - 3, x + 3, y + 3), name=f'T41_{x // 32}_{y // 32}'))
            taps += 1
    return None


def _finish(ui, spec, score, taps, bronze, gold):
    previous = revealed = None
    stars = world = 0
    exited = False
    for _ in ui.loop(skip_first=False, timeout=17.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return FAILED
        if ui.is_in_main():
            world += 1
            if world < 2:
                continue
            # A tap is not a point. Only a stable count or the actual third star
            # permits a gold claim, and the chest collector must still confirm it.
            if taps < bronze or (score < bronze and stars < 2):
                return FAILED
            reward = ui._mg_claim_all_rewards(spec, require_chest=True)
            return reward if taps >= gold and (score >= gold or stars >= 2) else FAILED
        world = 0
        if exited:
            continue
        result = _result_panel(ui.device.image)
        if not result:
            previous = revealed = None
            stars = 0
            continue
        button, three = result
        if previous != button:
            revealed = time.monotonic()
            previous = button
            stars = int(three)
            continue
        stars = stars + 1 if three else 0
        if stars >= 2 or (not three and time.monotonic() - revealed >= 3.2):
            ui.device.click(ClickButton(button, name='T41_RESULT_EXIT'))
            exited = True
    ui._mg_diag(spec, 'cloud_result')
    return FAILED


def play_cloud_challenge(ui, spec):
    """Count on the rail, then require a recognizable settlement or a verified return to the world."""
    params = spec.parsed_params()
    total = len(params['waveTags'].split(';'))
    bronze, gold = int(params['tier1']), int(params['tier3'])
    tolerance = int(params['clickTolerancePixels'])
    ui.device.screenshot_interval_set(.12)
    try:
        result = _count(ui, spec, total, gold, tolerance)
    finally:
        ui.device.screenshot_interval_set()
    if not result or result[0] != total:
        ui._mg_diag(spec, 'cloud_unconfirmed')
        return FAILED
    _, score, taps = result
    logger.info(f'T41 pl={spec.id}: last stable count {score}, gold {gold}, taps {taps}')
    return _finish(ui, spec, score, taps, bronze, gold)
