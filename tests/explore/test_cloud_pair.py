"""Far rail of PL20403: two small, parallel sheep below the orange question mark."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_pair
from tasks.explore.minigames.cloud_curls import CurlHistory


def _scene(x, *, gap=73, dy=0, question=True, star=False, single=False, noise=False):
    a = np.full((720, 1280, 3), (55, 74, 51), np.uint8)
    for i, u in enumerate((x,) if single else (x, x + gap)):
        y = 343 + dy * i
        cv2.ellipse(a, (u, y), (15, 10), 0, 0, 360, (218, 206, 192), -1)
        cv2.circle(a, (u + 5, y), 6, (65, 53, 49), -1)
        cv2.circle(a, (u + 6, y), 2, (167, 146, 136), -1)
        cv2.circle(a, (u - 16, y - 6), 4, (218, 206, 192), -1)
        if star:
            cv2.circle(a, (u - 12, 326), 7, (255, 182, 91), -1)
    if question:
        cv2.ellipse(a, (x + 15, 314), (6, 8), 0, -180, 90, (242, 109, 41), 3)
    if noise:
        a[300:370, :1100] = 217
    return a


@pytest.mark.parametrize('bad', [
    None, 'gap', 'height', 'single', 'missing', 'outside', 'bright', 'shape', 'extra_pair',
])
def test_pair_with_same_scale_and_question_above_left_animal(bad):
    a = _scene(810 if bad != 'outside' else 150, gap=46 if bad == 'gap' else 73,
               dy=12 if bad == 'height' else 0, question=bad != 'missing', single=bad == 'single',
               noise=bad == 'bright')
    if bad == 'shape':
        a = a[:540]
    if bad == 'extra_pair':
        a[:, :600] = _scene(305)[:, :600]
    pair = cloud_pair._find_pair(a)
    if bad:
        assert pair is None
    else:
        assert pair[0] == pytest.approx((810, 343), abs=3.)
        assert pair[1] == pytest.approx((883, 343), abs=3.)


@pytest.mark.parametrize('bad', [
    None, 'slow', 'opposite', 'frozen', 'stale', 'first', 'star', 'previous_star', 'unconfirmed',
    'shift', 'gap', 'tolerance', 'jp', 'other_wave', 'wrong_board', 'near', 'occupied',
])
def test_two_fresh_sheep_with_common_motion_and_a_free_tap(monkeypatch, bad):
    monkeypatch.setattr(cloud_pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    history = CurlHistory()
    tracker = SimpleNamespace(dense=bad != 'wrong_board', distant=bad != 'near', tracks=[])
    wave = 2 if bad == 'other_wave' else 4
    if bad != 'first':
        frame = _scene(819, star=bad == 'previous_star')
        assert history.observe(tracker, frame, [], 10., 32, wave, None, False) is None
    x = {'slow': 815, 'opposite': 842, 'frozen': 819}.get(bad, 798)
    a = _scene(x, star=bad == 'star', gap=65 if bad == 'shift' else 73)
    if bad == 'gap':
        history.observe(tracker, _scene(810, question=False), [], 10.2, 32, wave, None, False)
    prior = (254, 330) if bad == 'occupied' else None
    point = history.observe(tracker, a, [], 11.6 if bad == 'stale' else 10.5, 28 if bad == 'tolerance' else 32,
                            wave, prior, bad == 'unconfirmed')
    if bad:
        assert point == prior
        return
    assert point == pytest.approx((851, 343), abs=3.)
    assert history.observe(tracker, _scene(777), [], 11., 32, wave, None, False) == pytest.approx((757, 343), abs=3.)
    assert history.observe(tracker, _scene(756), [], 11.5, 32, wave, None, False) is None


def test_normal_tap_near_one_sheep_blocks_a_second_attempt_on_it():
    pair = cloud_pair.FencePair()
    assert pair.observe(_scene(819), 1., 32, (874, 343), False) == (874, 343)
    assert pair.observe(_scene(798), 1.5, 32, None, False) == pytest.approx((778, 343), abs=3.)
    assert pair.observe(_scene(777), 2., 32, None, False) is None


def _rainbow(x, *, missing=False, marked=False):
    a = np.full((720, 1280, 3), (55, 74, 51), np.uint8)
    cv2.ellipse(a, (x, 310), (55, 36), 0, 0, 360, (229, 211, 207), -1)
    cv2.circle(a, (x + 25, 303), 12, (100, 91, 85), -1)
    if not missing:
        cv2.circle(a, (x - 96, 266), 6, (247, 179, 100), -1)
    cv2.circle(a, (x - 136, 289), 10, (247, 179, 100), -1)
    if marked:
        cv2.circle(a, (x + 25, 255), 8, (247, 179, 100), -1)
    return a


@pytest.mark.parametrize('bad', [
    None, 'wrong_way', 'stationary', 'slow', 'jump', 'no_horn', 'missed', 'star', 'observing', 'jp', 'primary',
])
def test_only_the_unmarked_member_right_of_two_stars_is_considered(monkeypatch, bad):
    from tasks.explore.minigames.count_cloud import Cloud

    ram = cloud_pair.LastRam()
    monkeypatch.setattr(cloud_pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    hits = [] if bad == 'no_horn' else [Cloud(880, 308, 23, .86)]
    assert ram.observe(_rainbow(880, missing=bad == 'missed'), hits, 1., None, True) is None
    x = {'wrong_way': 928, 'stationary': 880, 'jump': 756}.get(bad, 832)
    occupied = (811, 303) if bad == 'primary' else None
    point = ram.observe(_rainbow(x, marked=bad == 'star'), [], 2.2 if bad == 'slow' else 1.5, occupied,
                        bad == 'observing')
    if bad:
        assert point == occupied
    else:
        assert point == pytest.approx((786, 310), abs=4.)
    if bad in (None, 'primary'):
        assert ram.observe(_rainbow(784), [Cloud(784, 310, 24, .81)], 2., None, False) is None
