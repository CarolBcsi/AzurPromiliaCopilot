"""PL20403 final pass, just before two white silhouettes overlap."""
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.explore.asset import MG_CLOUD_DISTANT_PROFILE
from module.base.button import get_button
from tasks.explore.minigames import cloud_crossing as crossing, cloud_front as front, cloud_pair, count_cloud


def _scene(mark=563, merge=False):
    a = np.full((720, 1280, 3), (55, 75, 38), np.uint8)
    if mark:
        cv2.ellipse(a, (mark, 321), (6, 8), 0, 0, 360, (242, 109, 41), -1)
    if merge:
        colour = (193, 179, 173)
        cv2.ellipse(a, (362, 432), (20, 20), 0, 0, 360, colour, -1)
        cv2.ellipse(a, (390, 478), (19, 24), 0, 0, 360, colour, -1)
        cv2.line(a, (362, 432), (390, 478), colour, 10)
    return a


@pytest.mark.parametrize('bad', [
    None, 'marker_lost', 'intermediate', 'unrelated', 'already_gone', 'different_rail', 'out_of_order',
    'no_marker', 'no_overlap', 'wrong_marker', 'scored', 'reset',
])
def test_left_grass_overlap_only_withholds_the_risky_tap(monkeypatch, bad):
    row = front.FrontRow()
    monkeypatch.setattr(front, '_profile', Mock(return_value=None))
    mark = None if bad == 'no_marker' else 503 if bad == 'wrong_marker' else 563
    before = _scene(mark, bad != 'no_overlap')
    assert row.observe(before, 1., None, True) is None
    if bad == 'intermediate':
        assert row.observe(_scene(538), 1.47, None, False) is None
    if bad == 'reset':
        assert row.observe(before[:342], 1.4, None, True) is None
    after = _scene(None if bad == 'marker_lost' else 598 if bad == 'different_rail' else 512)
    # K 12:12:49. The clean, scored crossing was farther left.
    point = {'unrelated': (635, 445), 'scored': (201, 426)}.get(bad, (265, 441))
    t = {'already_gone': 2.8, 'out_of_order': .7}.get(bad, 2.16)
    actual = row.observe(after, t, point, False)
    assert actual == (None if bad in (None, 'marker_lost', 'intermediate') else point)


@pytest.mark.parametrize('bad', [None, 'one', 'close', 'height', 'dim'])
def test_both_large_curls_must_have_a_bright_core_and_distinct_locations(bad):
    a = np.full((720, 1280, 3), 45, np.uint8)
    base = get_button(MG_CLOUD_DISTANT_PROFILE).templates[0].image_luma
    tile = cv2.resize(base, (23, 28), interpolation=cv2.INTER_AREA)
    for sign in (-1, 1):
        if sign == 1 and bad == 'one':
            continue
        x = 477 + sign * (8 if bad == 'close' else 14)
        y = 406 if sign == 1 and bad == 'height' else 418
        pixels = tile if sign == 1 else cv2.flip(tile, 1)
        light = pixels.astype(float) * (.72 if bad == 'dim' else 1.35)
        a[y-14:y+14, x-11:x+12] = np.clip(light[:, :, None], 0, 255)
    assert crossing.paired_curls(a, 477, 423, 66, 52) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'one', 'stale', 'reverse', 'height', 'too_wide', 'size', 'rail', 'weak', 'first_weak',
    'old_star', 'decoy', 'future_star', 'ordinary', 'observe',
])
def test_widening_fleece_needs_two_complete_faces_before_the_overlap(monkeypatch, bad):
    old = front.Profile(499, 414, 46, 46, 1049, .81, 616, 319, True)
    current = front.Profile(477, 423, 66, 52, 1312, .87, 606, 318, True)
    if bad == 'one':
        old = old._replace(paired=False)
    if bad == 'reverse':
        current = current._replace(x=512)
    if bad == 'height':
        current = current._replace(y=415)
    if bad == 'too_wide':
        current = current._replace(width=72)
    if bad == 'size':
        current = current._replace(area=1592)
    if bad == 'rail':
        current = current._replace(mark_x=620)
    if bad == 'weak':
        current = current._replace(score=.825)
    if bad == 'first_weak':
        old = old._replace(score=.77)
    if bad == 'old_star':
        old = None
    if bad == 'decoy':
        monkeypatch.setattr(count_cloud, '_crowded', lambda *args: True)
    if bad == 'future_star':
        monkeypatch.setattr(cloud_pair, '_available', lambda *args: False)
    monkeypatch.setattr(front, '_profile', Mock(side_effect=[old, current]))
    row = front.FrontRow()
    assert row.observe(_scene(616), 1., None, True) is None
    tap = (929, 409) if bad == 'ordinary' else None
    actual = row.observe(_scene(606), 2. if bad == 'stale' else 1.36, tap, bad == 'observe')
    assert actual == (tap if bad else (451, 427))
