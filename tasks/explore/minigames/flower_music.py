"""Synchronise 花灵演奏 to the live note stream, then schedule short, verified groups of touches."""

from __future__ import annotations

import math
import re
import time
from collections import deque

import cv2
import numpy as np

from assets.explore.asset import MG_MUSIC_BLUE, MG_MUSIC_BLUE_HELD, MG_MUSIC_PINK, MG_MUSIC_PINK_HELD
from module.device.control import TouchBuilder
from module.ocr.ocr import Ocr

# PL20357: the staff waves vertically but its grey judgement circle stays at x=515.
# During the opening measure the note heads travel 261/284 px in 389/435 ms.
HIT_X = 515
SCROLL_SPEED = 660.0
BLUE_BUTTON = (198, 622)
PINK_BUTTON = (1076, 622)
OCR_MUSIC_COMPLETION = Ocr((305, 475, 501, 533), name='OCR_MUSIC_COMPLETION')
STILL_IN_WORLD = object()


def inland_landing(ui, stop):
    """Choose a dry approach on the flower's own terrace when a run could overshoot a cliff."""
    target = stop.target
    if not target.height or not ui._has_nav_context():
        return None
    here = getattr(getattr(ui, 'minimap', None), 'position', None)
    if here is not None and math.dist(here, stop.position) <= 2.:
        return None
    # PL62068: the plateau ends 2 m beyond the petal. The lower layer
    # is 32 m down, first sampled at 5 m, outside the usual 4 m check.
    drop = ui._mg_target_above_ground(target.plane, *stop.position, target.height)
    if drop is None or drop < 5.:
        return None
    surface = ui._mg_target_above_surface(target.plane, *stop.position, target.height)
    if surface is None or abs(surface) > 1.5:
        return None
    return ui._find_inland_upper_pad(stop)


def _level_floor(mesh, point, height, tolerance):
    from tasks.map.route.navmesh import WATER_TAG

    layers = [mesh.height(t, point) for t in mesh.candidates(point, radius=.35)
              if mesh.tags[t] != WATER_TAG and mesh.contains(t, point)]
    return bool(layers) and all(abs(y - height) <= tolerance for y in layers)


def on_flower_terrace(ui, stop):
    """A minimap fix over the right x,z on the lower layer is not a valid place to walk from."""
    if not ui.is_in_main() or ui.is_field_combat():
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or not fix.local or fix.similarity < .68 or fix.inlier < .42
            or math.dist(fix.position, stop.position) > 10.):
        return False
    target = stop.target
    return _level_floor(ui.nav_walk(target.plane).mesh, fix.position, target.height, 3.)


def step_off_flower(ui, spec, base, here):
    """Back away on foot. At the exact centre use the direction to the performance stage."""
    mesh = None
    if hasattr(ui, 'nav_walk'):
        mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    candidates = [here, spec.pos[:2]]
    stage = spec.objects_by_tag('movePos')
    if mesh is not None and len(stage) == 1:
        candidates.append(spec.object_world_pos(stage[0])[:2])
    x, z, y = base
    for ref in candidates:
        radius = math.dist(ref, base[:2])
        if radius < .20:
            continue
        dx, dz = (ref[0] - x) / radius, (ref[1] - z) / radius
        # Check the step and another half metre for dismount/joystick carry.
        if mesh is not None and not all(_level_floor(mesh, (x + dx * r, z + dz * r), y, 1.5)
                                        for r in (0., .45, .90, 1.3, 1.8)):
            continue
        return x + dx * 1.3, z + dz * 1.3, y
    return None


def completion_percent(text):
    match = re.fullmatch(r'(\d{1,3}(?:\.\d{1,2})?)%', text.replace(' ', '').replace('％', '%'))
    if match:
        value = float(match[1])
        if 0 <= value <= 100:
            return value
    return None


def controls_visible(ui):
    # Blue briefly tints cyan on a normal hit (PL20357, 0.845 at matching colour).
    return ((ui.appear(MG_MUSIC_BLUE, similarity=0.82) or ui.appear(MG_MUSIC_BLUE_HELD))
            and (ui.appear(MG_MUSIC_PINK) or ui.appear(MG_MUSIC_PINK_HELD)))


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


def opening_heads(image):
    """Find the white glyph inside a coloured head, even against a matching backdrop."""
    # PL20212: pink petals merge into the purple and blue note edges. The white
    # glyph stays visible. Conversely, blue scenery particles have no glyph.
    staff = cv2.cvtColor(image[280:400, 460:1188], cv2.COLOR_RGB2HSV)
    white = cv2.inRange(staff, (0, 0, 229), (179, 50, 255))
    _, _, stats, _ = cv2.connectedComponentsWithStats(white)
    out = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (20 <= w <= 55 and 27 <= h <= 47 and 210 <= area <= 1120):
            continue
        cx, cy = x + w // 2, y + h // 2
        if not (HIT_X - 20 <= cx + 460 <= 1130 and 312 <= cy + 280 <= 364):
            continue
        patch = staff[cy - 22:cy + 22, cx - 22:cx + 22]
        colour = (patch[:, :, 1] > 35) & (patch[:, :, 2] > 179)
        if colour.mean() < .27:
            continue
        hue = np.median(patch[:, :, 0][colour])
        if 88 <= hue <= 114 and w <= 30 and h <= 38:
            kind = 1
        elif 145 <= hue <= 176 and w >= 30:
            kind = 2
        elif 115 <= hue < 145 and w >= 24:
            kind = 3
        else:
            continue
        if not any(abs(cx + 460 - px) < 22 for _, px in out):
            out.append((kind, cx + 460))
    return out


def _opening_fit(observations, chart):
    """Match distinct chart indices by colour and crossing time, allowing missed early notes."""
    offsets = {round(at - hit, 3) for at, colour in observations for hit, typ, _ in chart
               if typ == colour and abs(at - hit) <= .45}
    best = None
    for shift in offsets:
        indices = set()
        residuals = []
        for at, colour in observations:
            options = [(abs(at - hit - shift), i) for i, (hit, typ, _) in enumerate(chart)
                       if colour == typ and abs(at - hit - shift) <= .23]
            if options:
                error, index = min(options)
                indices.add(index)
                residuals.append(error)
        if len(indices) < 2 or min(indices) > 1 or len(residuals) < .62 * len(observations):
            continue
        # A sparse replay of PL20102 saw the first blue twice. Beatgame_05
        # could explain it as #2 plus one distant blue (#7) while ignoring
        # the intervening glyph. Require a third distinct note for long gaps.
        if len(indices) == 2 and max(indices) - min(indices) > 2:
            continue
        # A denser chart may contain a near-match for every visible event. Penalise
        # missing notes between the first and last matched indices, not just residuals.
        skipped = max(indices) + 1 - len(indices)
        score = len(residuals) - 2.35 * sum(residuals) - .28 * skipped - .7 * abs(shift)
        if best is None or score > best[0]:
            best = score, shift
    return best


def identify_chart(charts, controls_at, observations):
    """The same quest parameters can play different tracks. Match the rendered opening."""
    if len(observations) < 2:
        return None
    expected = controls_at + 3.4
    relative = [(crossing - expected, kind) for crossing, kind in observations]
    matches = []
    for name, chart in charts.items():
        fit = _opening_fit(relative, chart)
        if fit is not None:
            score, shift = fit
            matches.append((score, name, shift))
    if not matches:
        return None
    matches.sort(reverse=True)
    score, name, shift = matches[0]
    if score < 1.0 or (len(matches) > 1 and score - matches[1][0] < .45):
        return None
    return name, expected + .35 * shift


def input_lead(frame_time):
    """Compensate for part of the observed capture/input delay, bounded on very slow devices."""
    return max(0., min(frame_time * 0.40, 0.32))


def score_started(image):
    """The first percent fills a few magenta pixels at the left of the curved score bar."""
    start = cv2.cvtColor(image[640:649, 259:276], cv2.COLOR_RGB2HSV)
    filled = cv2.inRange(start, (135, 38, 90), (165, 255, 255))
    return cv2.countNonZero(filled) >= 6


class OpeningCalibration:
    """Recover a constant input offset when the first several played notes all miss."""

    def __init__(self, lead):
        self.lead = lead
        # PL12038: the blue press appeared on the pink note 261 ms later.
        # PL62044 also stayed at 0% after 38 dispatched notes. Try an earlier
        # press first, then test the other side once if the bar is still empty.
        self.trials = deque((lead + .18, lead - .15))
        self.attempted = 0
        self.last_batch = 0

    def update(self, image, sent):
        if not self.trials or sent <= self.attempted:
            return self.lead
        if score_started(image):
            self.trials.clear()
        elif sent - self.attempted >= 3 and self.attempted < self.last_batch < sent:
            # Two distinct batches with visible controls. Repeated screenshots
            # of the same batch and skipped chart entries are not attempts.
            self.lead = self.trials.popleft()
            self.attempted = sent
        self.last_batch = sent
        return self.lead


def _observed_shift(expected, captured, heads, notes):
    """Only unambiguous future notes supply timing. Long tails and particles are excluded."""
    offsets = []
    for kind, x in heads:
        if x < HIT_X + 30 or x > 1130:
            continue
        crossing = captured + (x - HIT_X) / SCROLL_SPEED
        candidates = [crossing - hit for hit, typ, _ in notes if typ == kind and abs(crossing - expected - hit) < .24]
        if len(candidates) == 1:
            offsets.append(candidates[0] - expected)
    if offsets:
        return float(np.median(offsets))
    return None


class SongClock:
    """Separate the video delay from actual drift relative to the opening beat."""

    def __init__(self, origin, frame_time):
        self.origin = origin
        self.expected = origin + min(.34, frame_time * .8)
        self.baseline = None
        self.samples = deque(maxlen=5)
        self.shift = 0.

    def update(self, received, heads, notes):
        # PL62067: a free-running midpoint correction added 179 ms to a clock
        # that was already hitting PERFECT. Received-frame timestamps contain
        # a persistent display delay. Estimate its median before adjusting.
        delta = _observed_shift(self.expected, received, heads, notes)
        if delta is not None:
            self.samples.append(delta)
        if delta is None or len(self.samples) < self.samples.maxlen:
            return self.origin + self.shift
        centre = float(np.median(self.samples))
        if self.baseline is None:
            self.baseline = centre
        target = float(np.clip(centre - self.baseline, -.055, .055))
        if abs(target - self.shift) > .035:
            self.shift += float(np.clip(target - self.shift, -.015, .015))
        return self.origin + self.shift


def group_end(chords, index, window):
    """Leave a screenshot gap after a release, not halfway through a dense run."""
    # PL62072: six taps followed by a hold leave 196-319 ms between taps.
    # Budget through release so the 4.43 s phrase fits without letting an
    # extended final hold carry the batch far past the next controls check.
    horizon = chords[index][0] + 5.4
    gaps = []
    for i in range(index, len(chords)):
        hit, _, _, duration = chords[i]
        release = hit + max(0.05, duration)
        if gaps and release > horizon:
            break
        if i + 1 == len(chords):
            return i + 1
        following = chords[i + 1][0]
        gap = following - release
        if gap >= window:
            return i + 1
        # A long closing chord scores continuously. Given equal gaps, leave
        # the camera check before a short tap rather than before that hold.
        gaps.append((round(gap, 3), chords[i + 1][3] < 1.0, i + 1))
        if following > horizon:
            break
    # If there is no completely safe gap, prefer the longest available one.
    return max(gaps)[2]


def play_due(device, chords, index, elapsed, frame_time=0.0, *, timing=None):
    """Batch dense groups on the touch clock. Never compress overdue events into a burst."""
    start = index
    while index < len(chords) and chords[index][0] < elapsed - 0.10:
        index += 1
    if timing is not None:
        timing['skipped'] += index - start
    window = min(max(0.65, frame_time * 1.35 + 0.16), 1.22)
    if index == len(chords) or chords[index][0] > elapsed + window:
        return index
    touch = TouchBuilder(device, contact=0)
    # The 115 BPM chart includes a 261 ms blue/pink pair and long notes separated by
    # 261 ms. After a hold, do not request a slow screenshot in such a narrow gap.
    stop = group_end(chords, index, window)
    cursor = round(elapsed * 1000)
    overhead = timing.get('overhead_ms', 0.) if timing is not None else 0.
    commands = 0
    while index < stop:
        when, left, right, duration = chords[index]
        wait = max(0, round(when * 1000 - cursor))
        if wait:
            touch.wait(wait)
        hold = max(50, round(duration * 1000 - overhead))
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
        cursor += wait + hold + 2 * overhead
        commands += 2
        index += 1
    device.stuck_record_clear()
    delay = touch.delay
    before = time.monotonic()
    touch.send()
    if timing is not None:
        # Each down/up pair in a dense run incurs a dispatch cost. Do not
        # compound it across the following notes, or learn a one-off stall.
        elapsed_ms = (time.monotonic() - before) * 1000
        extra = (elapsed_ms - delay) / commands
        if 0 < extra <= 25:
            timing['overhead_ms'] = .7 * overhead + .3 * extra
    return index
