"""PL20403 third rail. A large star can move past the generic detector's right edge."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_storm as storm
from tasks.explore.minigames.count_cloud import Cloud, _already_counted


def _view(i, bad=None):
    a = np.full((720, 1280, 3), (45, 80, 68), np.uint8)
    x, y = 389 - 72*i, 373 - 4*i
    u, v = 444 - 57*i, 305 - 13*i
    s, t = 583 - 50*i, 267 + 2*i
    if bad == 'jump':
        u = 393
    if bad == 'offset':
        v = 282
    if bad == 'other':
        s = 492
    if bad != 'front':
        cv2.ellipse(a, (u, v), (11, 10), 0, 0, 360, (247, 179, 112), -1)
    if bad != 'back':
        cv2.ellipse(a, (s, t), (6, 6), 0, 0, 360, (247, 179, 112), -1)
    if bad == 'third':
        cv2.ellipse(a, (686, 288), (8, 8), 0, 0, 360, (247, 179, 112), -1)
    hits = [Cloud(x, y, 30, .71 if bad == 'weak' else .79), Cloud(s-25, t+40, 24, .85)]
    if bad == 'duplicate':
        hits.append(Cloud(x+6, y+3, 31, .82))
    return a, hits


@pytest.mark.parametrize('bad', [
    None, 'before', 'front', 'back', 'third', 'duplicate', 'weak', 'jump', 'offset', 'other', 'stale',
    'frozen', 'pause', 'jp', 'different_tap', 'shape',
])
def test_veto_only_a_second_view_with_two_coherent_stars(monkeypatch, bad):
    agent = storm.BetweenStars()
    monkeypatch.setattr(storm, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    a, first = _view(0, 'front' if bad == 'before' else None)
    b, next_hits = _view(1, bad)
    if bad == 'shape':
        b = b[:500]
    if bad == 'frozen':
        a, first = b, next_hits
    assert agent.observe(a, first, 3., (617, 318), False) == (617, 318)
    if bad == 'pause':
        agent.reset()
    tap = (469, 310) if bad == 'different_tap' else (285, 371)
    result = agent.observe(b, next_hits, 4. if bad == 'stale' else 3.49, tap, False)
    if bad:
        assert result == tap
    else:
        assert not _already_counted(b, next_hits[0])
        assert result is None
