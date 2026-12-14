"""PL20403. Wait through a first jump, then follow one ram or the distant member of the next pair."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_open_pair as pair
from tasks.explore.minigames import count_cloud as cloud


def _jump():
    a = np.full((720, 1280, 3), (55, 75, 38), np.uint8)
    cv2.ellipse(a, (920, 375), (57, 50), 0, 0, 360, (208, 195, 177), -1)
    return a


def _touchdown(i, bad=None):
    a = np.full((720, 1280, 3), (55, 75, 38), np.uint8)
    x, y = 644 - 46 * i, 257 + 15 * i
    u, v = 674 - 92 * i, 562 - 12 * i
    if bad == 'right':
        u = 685
    if bad == 'before':
        u = x + 17
    if bad == 'below':
        v = 572
    if bad != 'arc':
        cv2.ellipse(a, (x, y), (33, 13), 0, 0, 360, (82, 118, 135), -1)
        a[y-14:y+15, x-2:x+3] = (55, 75, 38)
    if bad != 'green':
        a[y+14:y+29, x-26:x+27] = (74, 151, 92)
    if bad != 'body':
        cv2.ellipse(a, (u, v), (46, 34), 0, 0, 360, (218, 210, 192), -1)
    if bad == 'double':
        cv2.ellipse(a, (u + 112, v), (41, 30), 0, 0, 360, (218, 210, 192), -1)
    if bad == 'star':
        cv2.circle(a, (u, v - 50), 9, (246, 180, 90), -1)
    return a


@pytest.mark.parametrize('bad', [
    None, 'jp', 'first_scored', 'away', 'arc', 'green', 'body', 'before', 'right', 'below', 'double', 'star',
    'old_star', 'bank', 'missed', 'hold', 'age', 'freeze', 'decoy', 'normal',
])
def test_183944_initial_high_target_reverses_before_landing(monkeypatch, bad):
    monkeypatch.setattr(pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    search = pair.OpeningPair()
    original = (690, 388) if bad == 'away' else (888, 386)
    early = search.observe(_jump(), 1., original, False, first=bad != 'first_scored')
    assert early == (original if bad in ('jp', 'first_scored', 'away') else None)
    a = _touchdown(0, 'star' if bad == 'old_star' else None)
    b = a if bad == 'freeze' else _touchdown(1, bad)
    if bad == 'decoy':
        monkeypatch.setattr(cloud, '_crowded', lambda _, hit, point: point[0] < hit.x - 25)
    if bad == 'bank':
        monkeypatch.setattr(cloud, '_bank_star', lambda *a: True)
    assert search.observe(a, 2., None, True, first=True) is None
    if bad == 'missed':
        search.reset()
    ordinary = (286, 352) if bad == 'normal' else None
    point = search.observe(b, 3.2 if bad == 'age' else 2.59, ordinary, bad == 'hold',
                           first=bad not in ('first_scored', 'away'))
    if bad:
        assert point == ordinary
    else:
        assert point == pytest.approx((531, 550), abs=3.)


def _shadow(i, bad=None):
    a = np.full((720, 1280, 3), (56, 85, 39), np.uint8)
    x, y = 420 - 95 * i, 332 + 2 * i
    u, v = 685 - 57 * i, 313 - 4 * i
    if bad == 'reverse':
        u = 700
    cv2.ellipse(a, (x, y), (68, 51), 0, 0, 360, (215, 205, 184), -1)
    cv2.ellipse(a, (u, v), (45, 32), 0, 0, 360, (205, 198, 180), -1)
    colour = (84, 95, 137)
    if bad != 'ribbon':
        if i or bad == 'split':
            a[y+30:y+38, x-13:x-5] = colour
            a[y+30:y+38, x+8:x+16] = colour
        else:
            a[y+19:y+40, x+4:x+12] = colour
    if bad != 'shadow':
        if i:
            a[v+35:v+75, u-80:u+76] = colour
            a[v+35:v+95, u-80:u-72] = colour
        else:
            a[v+35:v+98, u-84:u-25] = colour
            a[v+42:v+80, u+38:u+74] = colour
            a[v+74:v+92, u-4:u+21] = colour
    if bad == 'star':
        cv2.circle(a, (u, v-42), 8, (242, 174, 89), -1)
    return a


@pytest.mark.parametrize('bad', [
    None, 'split', 'old_star', 'star', 'shadow', 'ribbon', 'reverse', 'normal', 'reset', 'observe', 'late', 'blocked',
])
def test_183954_split_cloud_and_broken_ribbon_can_only_lead_the_far_animal(monkeypatch, bad):
    search = pair.OpeningPair()
    monkeypatch.setattr(pair, 'game_lang', lambda: 'cn')
    a = _shadow(0, 'star' if bad == 'old_star' else bad)
    b = _shadow(1, bad)
    if bad == 'blocked':
        monkeypatch.setattr(cloud, '_crowded', lambda _, hit, p: p[0] < hit.x - 30)
    assert search.observe(a, 1., None, True) is None
    if bad == 'reset':
        search.reset()
    ordinary = (580, 306) if bad == 'normal' else None
    point = search.observe(b, 2.2 if bad == 'late' else 1.66, ordinary, bad == 'observe')
    if bad:
        assert point == ordinary
    else:
        assert point == pytest.approx((586, 309), abs=3.)
        assert search.used == {1}
        search.reset()
        assert search.observe(a, 3., None, True) is None
        assert search.observe(b, 3.66, None, False) is None
