"""PL20403: profiles and timestamps from the two unmarked turns at 18:40:09 and 18:40:14."""
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import cloud_front, cloud_pair, count_cloud
from tasks.explore.minigames.cloud_front import Profile

LEFT = (
    (0., Profile(553, 414, 49, 52, 1155, .789, 677, 319), 119.),
    (.48, Profile(506, 421, 49, 51, 1316, .774, 656, 324), 68.),
    (1.136, Profile(497, 437, 55, 54, 1484, .791, 638, 317), 83.),
)
CROSSING = (
    (0., Profile(343, 406, 52, 39, 848, .789, 495, 326), 147.),
    (.686, Profile(222, 426, 74, 49, 1591, .758, 468, 329), 124.),
    (1.06, Profile(194, 427, 59, 52, 1519, .792, 455, 326), 188.),
)


def _image(p, seed=10):
    image = np.full((720, 1280, 3), 60, np.uint8)
    # Grayscale texture with no orange pixels or game assets.
    tile = np.random.default_rng(seed).integers(60, 211, size=(52, 52, 1), dtype=np.uint8)
    image[p.y-26:p.y+26, p.x-26:p.x+26] = tile
    return image


@pytest.mark.parametrize('bad', [
    None, 'fast_capture', 'gap', 'other', 'stale', 'reversed', 'weak', 'different_texture',
    'stationary', 'size', 'crowded', 'near', 'decoy', 'future_star', 'primary', 'observe',
])
def test_turn_requires_fresh_horns_independent_motion_and_final_clearance(monkeypatch, bad):
    row = cloud_front.FrontRow()
    frames = list(LEFT)
    t, b, gap = frames[1]
    if bad == 'weak':
        b = b._replace(score=.73)
    if bad == 'stationary':
        b = b._replace(mark_x=677)
    if bad == 'reversed':
        b = b._replace(x=478)
    if bad == 'size':
        b = b._replace(area=1700)
    if bad == 'crowded':
        gap = 62.
    frames[1] = t, b, gap
    t, c, gap = frames[2]
    if bad == 'near':
        gap = 71.
    if bad == 'stale':
        t = 1.56
    frames[2] = t, c, gap
    if bad == 'fast_capture':
        frames.insert(1, (.24, b._replace(x=529, y=419, mark_x=666), 84.))
    if bad == 'decoy':
        monkeypatch.setattr(count_cloud, '_crowded', lambda *args: True)
    if bad == 'future_star':
        monkeypatch.setattr(cloud_pair, '_available', lambda *args: False)

    def profile(image, trail):
        if i == 1 and bad == 'gap':
            return None
        if i == 1 and bad == 'other':
            trail.append((CROSSING[1][1], 120.))
        trail.append((p, gap))

    monkeypatch.setattr(cloud_front, '_profile', profile)
    for i, (t, p, gap) in enumerate(frames):
        a = _image(p, 14 if i == 1 and bad == 'different_texture' else 10)
        tap = (501, 429) if bad == 'primary' and i == 1 else None
        result = row.observe(a, t, tap, bad == 'observe')
        assert result == ((507, 437) if bad in (None, 'fast_capture') and i == len(frames)-1 else tap)


@pytest.mark.parametrize('bad', [None, 'old', 'elsewhere', 'gap', 'ambiguous'])
def test_crossing_rejects_a_proposal_for_the_same_animal_on_its_return(monkeypatch, bad):
    row = cloud_front.FrontRow()
    extra = (
        (1.756, Profile(168, 448, 66, 53, 1522, .819, 428, 326), 116.),
        (2.406, Profile(225, 438, 69, 45, 1725, .775, 403, 322), 80.),
        (2.756, Profile(257, 431, 69, 43, 1699, .796, 390, 325), 140.),
    )

    def profile(image, trail):
        if t > 1.8 and bad == 'gap':
            return None
        if t > 1.8 and bad == 'ambiguous':
            trail.append((extra[0][1], 100.))
        trail.append((p, gap))

    monkeypatch.setattr(cloud_front, '_profile', profile)
    for t, p, gap in (*CROSSING, *extra):
        assert row.observe(_image(p), t, None, False) == ((175, 427) if t == 1.06 else None)
    monkeypatch.setattr(cloud_front, '_profile', Mock(return_value=None))
    tap = (423, 435) if bad == 'elsewhere' else (271, 432)
    assert row.observe(_image(p), 3.8 if bad == 'old' else 3.106, tap, False) == (tap if bad else None)
