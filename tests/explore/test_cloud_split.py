"""PL20403. The scored companion turns away while the unmarked curl moves left."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from assets.explore.asset import MG_CLOUD_BANK_STAR
from module.base.button import get_button
from tasks.explore.minigames import cloud_front as front, cloud_pair, count_cloud
from tasks.explore.minigames.cloud_curls import CurlHistory

FIRST = front.Profile(193, 424, 64, 54, 1287, .804, 446, 329)
LAST = front.Profile(163, 423, 69, 55, 1837, .774, 434, 324)


def _scene(i, p, bad):
    a = np.full((720, 1280, 3), (56, 72, 39), np.uint8)
    x, y = (289, 437) if i == 0 else (318, 430)
    u, v = (299, 399) if i == 0 else (323, 391)
    if bad == 'still':
        x, y, u, v = 289, 437, 299, 399
    if bad != 'body':
        cv2.ellipse(a, (x, y), (33, 20), 0, 0, 360, (210, 183, 165), -1)
        cv2.circle(a, (x+6, y), 12, (82, 58, 43), -1)
    if bad != 'star':
        tile = get_button(MG_CLOUD_BANK_STAR).templates[0].image
        a[v-11:v+12, u-11:u+12] = cv2.resize(tile, (23, 23))
    if bad == 'duplicate':
        cv2.circle(a, (267, 379), 7, (247, 179, 112), -1)
    if bad == 'body_drift':
        a[410:, 220:355] = np.roll(a[410:, 220:355], -19, axis=1)
    texture = np.random.default_rng(42).integers(50, 222, (52, 86, 1), dtype=np.uint8)
    if bad == 'flat':
        texture[:] = 122
    if bad == 'mismatch':
        texture[:, :56] = np.roll(texture[:, :56], 17, axis=0)
    if bad == 'other_curl':
        texture[:, 56:] = np.roll(texture[:, 56:], 17, axis=0)
    a[p.y-26:p.y+26, p.x-43:p.x+43] = texture
    return a


@pytest.mark.parametrize('bad', [
    None, 'shape', 'star', 'previous_star', 'duplicate', 'body', 'still', 'body_drift', 'flat', 'mismatch',
    'other_curl', 'crowded', 'decoy', 'future_star', 'weak', 'gap', 'ambiguous', 'reversed', 'marker',
    'height', 'late', 'early', 'normal', 'no_tap', 'other_wave', 'jp', 'riverbank', 'frozen', 'near_tap',
])
def test_two_consistent_curls_and_a_star_on_the_departing_neighbour(monkeypatch, bad):
    tracker = SimpleNamespace(dense=bad != 'riverbank', distant=True, tracks=[])
    history = CurlHistory()
    wave = 3 if bad == 'other_wave' else 4
    b = LAST
    if bad == 'weak':
        b = b._replace(score=.735)
    if bad == 'reversed':
        b = b._replace(x=197)
    if bad == 'marker':
        b = b._replace(mark_x=450)
    if bad == 'height':
        b = b._replace(y=432)
    a = _scene(0, FIRST, 'star' if bad == 'previous_star' else None)
    z = _scene(1, b, bad)
    if bad == 'frozen':
        z = a.copy()
    if bad == 'shape':
        z = z[:610]
    if bad == 'future_star':
        monkeypatch.setattr(cloud_pair, '_available', lambda *args: False)
    if bad == 'decoy':
        monkeypatch.setattr(count_cloud, '_crowded', lambda _, hit, point: point[0] < hit.x - 12)
    monkeypatch.setattr(cloud_pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')

    def profile(image, trail):
        if image is a:
            trail.append((FIRST, 96.88))
        elif image is z:
            trail.append((b, 64. if bad == 'crowded' else 155.))
            if bad == 'ambiguous':
                trail.append((FIRST, 108.))

    monkeypatch.setattr(front, '_profile', profile)
    previous = (181, 419) if bad == 'near_tap' else None
    assert history.observe(tracker, a, [], 1., 32, wave, previous, False) == previous
    if bad == 'gap':
        assert history.observe(tracker, a.copy(), [], 1.16, 32, wave, None, False) is None
    original = (757, 338) if bad == 'normal' else None
    stamp = {'early': 1.15, 'late': 1.90}.get(bad, 1.357)
    point = history.observe(tracker, z, [], stamp, 32, wave, original, bad == 'no_tap')
    if bad:
        assert point == original
    else:
        assert point == (142, 423)
        assert history.observe(tracker, a, [], 2., 32, wave, None, False) is None
        assert history.observe(tracker, z, [], 2.357, 32, wave, None, False) is None
