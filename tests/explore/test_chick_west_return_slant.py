"""Verify the high flick, level spread and separate folded pair on the western 227° return."""
from dataclasses import replace

import numpy as np
import pytest

from tasks.explore.minigames import chick_west_return as west
from tests.explore.test_chick_airborne import _seed
from tests.explore.test_chick_west_return import FIX, _scene

SLANT = replace(FIX, position=(161.22, -475.32), camera=227.2, similarity=.968, inlier=.745)


def _slant(phase, shift=0):
    a = np.full((720, 1280, 3), 11, np.uint8)
    a[343:446, 761:922] = 21
    a[343:446:2, 761:922] = 59
    for row, values in enumerate(((40, 28, 32), (37, 28, 31), (18, 22, 27))):
        y = 468 + 19*row
        for col, value in enumerate(values):
            x = 808 + 31*col
            a[y:y+19, x:x+31] = value
            a[y:y+19, x:x+31:2] += 9
            a[y:y+19, x+1:x+31:2] -= 9
    if phase == 'turn':
        shape = [(0, 42, 48), (16, 21, 79), (47, 53, 43), (58, 67, 25)]
        x, y, h = 596, 407, 60
        a[375:398, 551:684] = (43, 49, 59)
    elif phase == 'spread':
        shape = [(25, 33, 45), (0, 18, 84), (9, 18, 78), (30, 43, 33)]
        x, y, h = 599, 405, 43
    else:
        shape = [(0, 26, 36), (16, 26, 47), (50, 61, 23), (61, 74, 18)]
        x, y, h = 598, 398, 54
    for rows, (start, end, width) in zip(np.array_split(np.arange(h), 4), shape):
        for row, offset in zip(rows, np.linspace(start, end, len(rows))):
            left = x + round(offset) + shift
            patch = a[y+row, left:left+width]
            patch[:] = (120, 156, 62) if phase != 'fold' or not shift else (100, 156, 42)
            if phase == 'fold':
                patch[::2] = (120, 170, 62) if not shift else (96, 170, 42)
                patch[::37] = (120, 190, 62) if not shift else (96, 190, 42)
            else:
                patch[(0 if phase == 'turn' else 1)::2] = (120, 180, 62)
                if phase == 'turn':
                    patch[3::19] = (120, 180, 62)
    _seed(a, (642 if phase == 'fold' else 643)+shift, 173 if phase == 'turn' else 149+shift*2, True)
    if phase == 'fold' and shift:
        light = a[97:208, 583:687]
        light[light[:, :, 1] > 134] -= np.array([35, 35, 35], np.uint8)
    return a


@pytest.mark.parametrize('bad', [
    None, 'angle', 'old', 'outside', 'jump', 'local', 'plane', 'nan', 'inlier', 'similarity', 'jp', 'position',
    'frozen', 'wrong_turn', 'second_turn', 'high_light', 'misplaced', 'green', 'side', 'ledge', 'blur',
    'reverse', 'glare', 'old_rock', 'early', 'stood', 'mixed', 'changed_heading', 'stale', 'late', 'shape',
    'fixed_light', 'fixed_leaf', 'missing_stem', 'second_body', 'delayed',
])
def test_227_degree_profile_needs_four_consecutive_independent_views(clock, monkeypatch, bad):
    a, b = _slant('turn'), _slant('spread', 1)
    c, d = _slant('fold'), _slant('fold', 3)
    fix = replace(SLANT, **{
        'angle': {'camera': 225.}, 'outside': {'camera': 229.1}, 'jump': {'camera': 228.9},
        'plane': {'plane': 101000}, 'nan': {'camera': float('nan')}, 'local': {'local': False},
        'position': {'position': (161.10, -475.33)}, 'inlier': {'inlier': .67}, 'similarity': {'similarity': .93},
    }.get(bad, {}))
    if bad == 'jp':
        monkeypatch.setattr(west, 'game_lang', lambda: 'jp')
    if bad == 'old':
        fix = FIX
    if bad == 'frozen':
        b = a.copy()
    if bad == 'wrong_turn':
        a = _slant('spread')
    if bad == 'second_turn':
        b = _slant('turn', 1)
    if bad == 'high_light':
        a[97:208, 583:687] = b[97:208, 583:687]
    if bad == 'misplaced':
        a[97:208, 583:687] = 11
        _seed(a, 619, 172, True)
    if bad == 'green':
        b[97:208, 583:687, 0] = b[97:208, 583:687, 1]
    if bad == 'side':
        _seed(b, 850, 390, False)
    if bad == 'ledge':
        b[482:532, 530:728] = 110
    if bad == 'blur':
        a[343:446, 761:922] = 39
    if bad == 'reverse':
        a[468:524, 808:902] = a[468:524, 808:902][:, ::-1].copy()
    if bad == 'old_rock':
        a[468:524, 808:902] = _scene(True)[468:524, 808:902]
    if bad == 'glare':
        b[344:364, 765:791] = 224
    clock.tick(3.)
    history = [(SLANT, a, clock.now - (1.55 if bad == 'delayed' else .63)), (fix, b, clock.now)]
    if bad == 'stale':
        clock.tick(.7)
    spread = west.west_spread(history)
    if bad not in (None, 'early', 'late', 'stood', 'mixed', 'changed_heading', 'shape',
                   'fixed_light', 'fixed_leaf', 'missing_stem', 'second_body'):
        assert spread is None
        return
    assert spread is not None
    clock.tick(2.4 if bad == 'early' else 6.9 if bad == 'late' else 4.06)
    if bad == 'stood':
        c = _slant('spread')
    if bad == 'mixed':
        c, d = _scene(False), _scene(False, 3)
        fix = FIX
    if bad == 'changed_heading':
        fix = replace(fix, camera=228.9)
    if bad == 'shape':
        c = c[:695]
    if bad == 'fixed_light':
        d[97:208, 583:687] = c[97:208, 583:687]
    if bad == 'fixed_leaf':
        d[373:493, 548:732] = c[373:493, 548:732]
    if bad == 'missing_stem':
        d[428:456, 571:720] = 11
    if bad == 'second_body':
        d[386:449, 552:577] = (120, 165, 62)
    assert west.west_landed(spread, fix, fix, c, d) is (bad is None)
