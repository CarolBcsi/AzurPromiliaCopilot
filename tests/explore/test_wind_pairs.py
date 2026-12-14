"""Reproduce the two flowering positions with two moving notes and one extra note."""
from dataclasses import replace

import numpy as np
import pytest

from tasks.explore.minigames.wind_notes import paired_notes, rose_together


def _view(index, notes):
    a = np.zeros((720, 1280, 3), np.uint8)
    if index == 1:
        leaves = [(603, 430, 23, 43), (692, 450, 22, 59)]
        plant = (589, 296, 24, 26)
    else:
        leaves = [(705, 465, 24, 62), (671, 477, 17, 46)]
        plant = (746, 282, 27, 42)
    for x, y, w, h in [*leaves, plant]:
        for i in range(h):
            radius = round(w * (.5-abs(i/h-.5)*.8))
            a[y-h//2+i, x-radius:x+radius] = (34, 128, 79)
    x, y, w, h = plant
    a[y-h//2-8:y-h//2, x+10:x+18] = (212, 212, 223)
    for x, y in notes:
        a[y-4:y+4, x-4:x+4] = (145, 167, 224)
    return a


@pytest.mark.parametrize('index,projected,initial,later', [
    (1, 604, ((612, 293), (611, 330), (615, 373)), ((608, 270), (613, 344))),
    (2, 737, ((681, 350), (667, 365)), ((688, 318), (674, 333), (687, 336))),
])
@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'static_note', 'sideways', 'speed', 'moved', 'other_plant', 'no_notes', 'only_one',
    'hidden', 'bearing', 'other_step', 'shrunk', 'noise',
])
def test_two_consistent_rising_notes_with_both_leaves(index, projected, initial, later, bad):
    a = paired_notes(_view(index, initial), projected, index)
    assert a
    image = _view(index, later)
    if bad == 'duplicate':
        image = _view(index, initial)
    if bad == 'noise':
        image = _view(index, [(x+1, y+1) for x, y in initial])
    if bad == 'no_notes':
        image = _view(index, [])
    if bad == 'only_one':
        image = _view(index, later[:1])
    if bad == 'hidden':
        image[399:] = 0
    if bad == 'shrunk':
        image = image[::2, ::2]
    b = paired_notes(image, projected + (50 if bad == 'bearing' else 0), 3 if bad == 'other_step' else index)
    if bad == 'static_note':
        b = replace(b, notes=(later[0], initial[-1]))
    if bad == 'sideways':
        b = replace(b, notes=tuple((x+44, y) for x, y in later))
    if bad == 'speed':
        b = replace(b, notes=((initial[0][0], initial[0][1]-51), (initial[-1][0], initial[-1][1]-15)))
    if bad == 'moved':
        b = replace(b, bloom=(632, 410))
    if bad == 'other_plant':
        b = replace(b, next_plant=(714, 298))
    assert rose_together(a, b) is (bad is None)
