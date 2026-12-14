"""PL20403: follow one unmarked ram after a scored companion's ribbon splits."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_open_pair as pair
from tasks.explore.minigames import count_cloud as cloud
from tests.explore.test_cloud_jump import _shadow


def _before(bad):
    a = _shadow(0, 'star' if bad == 'old_star' else 'split' if bad == 'split' else None)
    if bad != 'old_mark':
        cv2.ellipse(a, (355, 287), (11, 11), 0, 0, 360, (247, 179, 112), -1)
    return a


def _after(bad):
    image = np.full((720, 1280, 3), (56, 85, 39), np.uint8)
    colour = (84, 95, 137)
    x, y = 382, 328
    u, v = 646, 318
    cv2.ellipse(image, (x, y), (55, 48), 0, 0, 360, (215, 205, 184), -1)
    cv2.ellipse(image, (u, v), (45, 30), 0, 0, 360, (205, 198, 180), -1)
    if bad != 'left':
        image[y+39:y+51, x+4:x+12] = colour
    if bad != 'right':
        image[y+37:y+49, x+29:x+37] = colour
    if bad != 'mark':
        cv2.ellipse(image, (330 if bad == 'drift' else 319, 281), (10, 10), 0, 0, 360, (247, 179, 112), -1)
    if bad != 'ribbon':
        image[v+26:v+33, u-30:u+31] = colour
        image[v+32:v+43, u-3:u+2] = colour
    if bad != 'shadow':
        image[v+45:v+94, u-82:u+80] = colour
        image[v+29:v+96, u-88:u-78] = colour
    if bad == 'star':
        cv2.circle(image, (u, v-42), 8, (242, 174, 89), -1)
    return image


@pytest.mark.parametrize('bad', [
    None, 'left', 'right', 'star', 'old_star', 'shadow', 'ribbon', 'mark', 'old_mark', 'split', 'drift',
    'decoy', 'bank', 'observe', 'reset', 'prior', 'occupied', 'age', 'jp',
])
def test_fading_bolt_requires_one_marked_companion_and_two_clean_far_views(monkeypatch, bad):
    search = pair.OpeningPair()
    before, after = _before(bad), _after(bad)
    if bad == 'decoy':
        monkeypatch.setattr(cloud, '_crowded', lambda _, hit, p: p[0] < hit.x - 25)
    if bad == 'bank':
        monkeypatch.setattr(cloud, '_bank_star', lambda image, hit: image is before)
    monkeypatch.setattr(pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    tap = (650, 310) if bad == 'prior' else (1155, 298)
    assert search.observe(before, 1., tap, False) == tap
    if bad == 'reset':
        search.reset()
    original = (524, 443) if bad == 'occupied' else None
    point = search.observe(after, 2.2 if bad == 'age' else 1.45, original, bad == 'observe')
    if bad:
        assert point == original
    else:
        assert point == pytest.approx((605, 318), abs=1.)
        assert search.used == {1}
        search.reset()
        assert search.observe(before, 3., None, True) is None
        assert search.observe(after, 3.45, None, False) is None
