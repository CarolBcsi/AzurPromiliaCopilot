"""Use the two individually marked animals as evidence for one unmarked horn in the middle."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_storm as storm
from tasks.explore.minigames import count_cloud as cloud


def _scene(i, bad=None):
    a = np.full((720, 1280, 3), (45, 80, 68), np.uint8)
    x, y = 531 - 45 * i, 311 + 5 * i
    u, v = 383 - 24 * i, 305 - 8 * i
    s, t = 623 - 14 * i, 268 + 7 * i
    if bad == 'direction':
        s = 635
    if bad == 'level':
        t += 33
    if bad != 'left':
        cv2.ellipse(a, (u, v), (11, 10), 0, 0, 360, (247, 179, 112), -1)
    if bad != 'right':
        cv2.ellipse(a, (s, t), (7, 7), 0, 0, 360, (247, 179, 112), -1)
    if bad == 'third':
        cv2.circle(a, (340, 255), 8, (247, 179, 112), -1)
    if bad == 'star':
        cv2.circle(a, (x, y - 45), 8, (247, 179, 112), -1)
    hits = [cloud.Cloud(x, y, 24, .71 if bad == 'weak' else .85)]
    if bad != 'missing_horn':
        hits.append(cloud.Cloud(646 - 71*i, 314 + 13*i, 26, .77))
    if bad == 'neighbour':
        hits.append(cloud.Cloud(x - 50, y + 9, 21, .86))
    return a, hits


@pytest.mark.parametrize('bad', [
    None, 'left', 'right', 'star', 'third', 'weak', 'missing_horn', 'level', 'neighbour', 'direction', 'slow',
    'other_tap', 'original', 'prior', 'observe', 'reset', 'freeze', 'decoy', 'bank_star', 'jp', 'shape',
])
def test_164512_observe_unmarked_horn_between_both_stars_once(monkeypatch, bad):
    agent = storm.BetweenStars()
    a, first = _scene(0)
    b, second = _scene(1, bad)
    monkeypatch.setattr(storm, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    if bad == 'shape':
        b = b[:500]
    if bad == 'freeze':
        b, second = a, first
    if bad == 'bank_star':
        monkeypatch.setattr(cloud, '_bank_star', lambda *args: True)
    if bad == 'decoy':
        monkeypatch.setattr(cloud, '_crowded', lambda _, hit, p: p[0] < hit.x - 30)
    if bad == 'prior':
        assert agent.observe(a, first, 3., (498, 312), False) == (498, 312)
        agent.reset()
    assert agent.observe(a, first, 4., None, True) is None
    if bad == 'reset':
        agent.reset()
    original = {'original': (436, 318), 'other_tap': (950, 410)}.get(bad)
    point = agent.observe(b, second, 5. if bad == 'slow' else 4.42, original, bad == 'observe')
    if bad:
        assert point == original
    else:
        assert point == (438, 316)
        agent.reset()
        assert agent.observe(a, first, 6., None, True) is None
        assert agent.observe(b, second, 6.42, None, False) is None
