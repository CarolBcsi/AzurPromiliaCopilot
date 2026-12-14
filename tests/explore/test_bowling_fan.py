"""PL12035 night views. No real user frames, rolls, or camera input."""
import math
from dataclasses import replace

import numpy as np
import pytest

from tasks.explore.minigames import bowling_fan as fan
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_bowling import _camera_frame

# Side-barrel centres measured in the independent watch frames. Exclude
# central barrel 8, which was directly behind the obstruction at x=642.
MEASURED = {
    -14.72: [(393, 362), (506, 349), (601, 334), (972, 347), (1083, 375)],
    8.24: [(262, 367), (378, 345), (732, 336), (820, 354), (959, 375)],
    12.06: [(211, 372), (333, 347), (695, 336), (783, 351), (914, 370)],
    -23.73: [(482, 357), (588, 347), (688, 330), (1086, 358)],
    23.31: [(195, 358), (591, 336), (678, 348), (800, 365)],
}

# Synthetic projections of the actual outer columns when pointing to
# each rail. No capture exists at the intended bounce angles yet.
SIDES = {
    -42.: [(645, 354), (755, 350), (864, 343)],
    -40.: [(627, 353), (736, 349), (844, 341)],
    -38.: [(610, 354), (718, 349), (823, 341)],
    38.: [(449, 342), (545, 352), (669, 365)],
    39.2: [(437, 342), (533, 353), (658, 365)],
    40.: [(428, 342), (526, 353), (651, 365)],
    41.2: [(416, 343), (515, 353), (640, 365)],
    42.: [(407, 344), (507, 353), (633, 365)],
}


def _barrel(image, x, y, *, rim=True):
    image[y-14:y+15, x-16:x+17] = (75, 101, 93)
    if rim:
        for i in (-18, -12):
            image[y+i-1:y+i+2, x-9:x+9] = (124, 156, 162)
        image[y-16:y-13, x-8:x+8] = (41, 63, 76)


def _rail(image, yaw, *, invert=False, shift=0):
    a = math.radians(yaw)
    distance = 3. + 8.293 * math.cos(a)
    cx = 640. - 640. * 8.293 * math.sin(a) / distance
    scale = 11.293 / distance
    slope = -1470. * math.sin(a) / (640. * (8.293 + 3. * math.cos(a)))
    if invert:
        slope = -slope
    for col in range(max(0, round(cx) - 80), min(1280, round(cx) + 81)):
        y = round(252. + 1470. / distance + (col - cx) * slope) + shift
        image[y-round(26*scale):y+round(37*scale), col] = (33, 80, 107)
        for offset in (-15, 14):
            row = y + round(scale * offset)
            image[row-2:row+3, col] = (26, 38, 53)


@pytest.mark.parametrize('angle,positions', {**MEASURED, **SIDES}.items())
def test_three_or_more_distinct_rims_and_the_projected_fence_agree(angle, positions):
    scene = _camera_frame()
    _rail(scene, angle)
    for x, y in positions:
        _barrel(scene, x, y)
    original = scene.copy()
    yaw = fan.fan_yaw(minigame_spec(12035), scene)
    assert yaw == pytest.approx(angle, abs=.35)
    assert np.array_equal(scene, original)


@pytest.mark.parametrize('angle', [-40., 39.2])
@pytest.mark.parametrize('bad', [
    'other', 'stale', 'jp', 'shape', 'overhead', 'one', 'two', 'colour', 'missing_rim',
    'wrong_tilt', 'no_fence', 'shifted', 'wrong_side', 'wrong_depth', 'unrelated', 'ambiguous', 'single_rail',
])
def test_no_heading_from_one_colour_a_repeated_face_or_the_wrong_rail(monkeypatch, angle, bad):
    spec = minigame_spec(12035)
    if bad == 'other':
        spec = minigame_spec(20095)
    if bad == 'stale':
        spec = replace(spec, objects=tuple(obj for obj in spec.objects if obj.idx != 23))
    if bad == 'jp':
        monkeypatch.setattr(fan, 'game_lang', lambda: 'jp')
    image = _camera_frame(overhead=bad == 'overhead')
    if bad != 'no_fence':
        _rail(image, -angle if bad == 'wrong_side' else angle,
              invert=bad == 'wrong_tilt', shift=13 if bad == 'shifted' else 0)
    if bad == 'single_rail':
        image[414:457] = 0
    points = SIDES[angle][:{'one': 1, 'two': 2}.get(bad, 3)]
    for i, (x, y) in enumerate(points):
        if i == 1 and bad == 'wrong_depth':
            y += 14
        if i == 1 and bad == 'unrelated':
            x += 38
        _barrel(image, x, y, rim=bad != 'colour' and not (i == 2 and bad == 'missing_rim'))
    if bad == 'ambiguous':
        for x, y in SIDES[-40. if angle > 0 else 39.2]:
            _barrel(image, x, y)
    if bad == 'shape':
        image = image[:-2]
    assert fan.fan_yaw(spec, image) is None


def test_hidden_central_barrel_is_never_an_independent_camera_heading():
    image = _camera_frame(642, side=.7)
    _rail(image, 0.)
    _barrel(image, 642, 342)
    assert fan.fan_yaw(minigame_spec(12035), image) is None


def _opening(stage, bad=None):
    image = _camera_frame(overhead=bad == 'overhead')
    # Samples at the endpoints of the visible launch-line sections.
    sections = (
        ((360, 483, 520, 485), (900, 458, 1060, 454)),
        ((400, 490, 600, 411), (660, 408, 960, 431)),
        ((300, 442, 580, 408), (720, 438, 900, 526)),
    )
    for i, (x0, y0, x1, y1) in enumerate(sections[stage]):
        if i and bad == 'one':
            continue
        if i and bad == 'tilt':
            y0 -= 48
            y1 += 48
        for x in range(x0, x1):
            y = round(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
            image[y-14:y+15, x] = (40, 152, 220)
    if bad == 'grass':
        image[524:561, 380:545] = (64, 87, 67)
    if bad == 'blue':
        image[524:561, 380:450] = (36, 110, 147)
    return image


@pytest.mark.parametrize('stage', [0, 1, 2])
@pytest.mark.parametrize('bad', [None, 'one', 'tilt', 'overhead', 'grass', 'blue', 'other', 'jp'])
def test_opening_requires_both_launch_lines_and_the_ground_below(monkeypatch, stage, bad):
    if bad == 'jp':
        monkeypatch.setattr(fan, 'game_lang', lambda: 'jp')
    spec = minigame_spec(20095 if bad == 'other' else 12035)
    image = _opening(stage, bad)
    assert fan.opening_view(spec, image) == (None if bad else stage)
    assert fan.fan_yaw(spec, image) is None
