"""PL11027 second column. A 2D position is evidence of two possible floors, not of a landing."""
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import chick_ascent as ascent
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.walk import load_walk

BEFORE = (-81.24, -452.32)
AFTER = (-81.15, -452.28)
COLUMN = (-81.162, -452.028)


@pytest.fixture
def ridge():
    spec = minigame_spec(11027)
    points = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    # The first four pickups, the two-seed ascent, and the next column's bottom.
    picked = [points[i] for i in (10, 17, 4, 1, 2, 3, 7)]
    pending = [p for p in points if p not in picked]
    return spec, points, pending, load_walk(spec.plane).mesh


@pytest.mark.parametrize('before,after,upper,lower', [
    (BEFORE, AFTER, 128.804, 126.861),
    (BEFORE, BEFORE, 128.761, 126.856),
    (COLUMN, COLUMN, 128.796, 126.756),
])
def test_both_surfaces_matter_for_a_second_lift(ridge, before, after, upper, lower):
    spec, points, pending, mesh = ridge
    evidence = ascent.ridge_column(spec, pending, points[6], points[7][2], 18, mesh, before, after)
    assert evidence.upper == pytest.approx(upper, abs=.002)
    assert evidence.lower == pytest.approx(lower, abs=.002)
    assert evidence.middle_rise == pytest.approx(132.005 - upper, abs=.002)
    assert evidence.top_rise == pytest.approx(134.305 - upper, abs=.002)
    # First stack reaches 6.304 m above its floor. The next stack's
    # top needs more than that if the chick actually landed underneath.
    ground, = ascent._ridge_layers(mesh, points[1][:2])
    assert evidence.top_rise < points[3][2] - ground < points[5][2] - evidence.lower
    assert len(pending) == 11 and points[5] in pending and points[6] in pending


@pytest.mark.parametrize('fault', [
    'jp', 'other', 'stale', 'total', 'six', 'eight', 'unrelated', 'duplicate', 'middle_already',
    'wrong_seed', 'left', 'move', 'nan', 'none', 'edge', 'wrong_size', 'no_mesh', 'no_tags', 'no_y',
    'lower_only', 'upper_only', 'triple', 'height', 'rim_drop', 'water',
])
def test_ridge_geometry_cannot_be_reused_after_falling_or_a_changed_count(ridge, monkeypatch, fault):
    spec, points, pending, mesh = ridge
    total, dest, height, before, after = 18, points[6], points[7][2], BEFORE, AFTER
    if fault == 'jp':
        monkeypatch.setattr(ascent, 'game_lang', lambda: 'jp')
    if fault == 'other':
        spec = minigame_spec(10101)
    if fault == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if fault == 'total':
        total = 19
    if fault == 'six':
        pending.append(points[7])
    if fault == 'eight':
        pending.remove(points[6])
    if fault == 'unrelated':
        pending[0] = points[10]
    if fault == 'duplicate':
        pending[0] = pending[-1]
    if fault == 'middle_already':
        height = dest[2]
    if fault == 'wrong_seed':
        dest = points[5]
    if fault == 'left':
        after = (-79.86, -455.76)
    if fault == 'move':
        after = COLUMN
    if fault == 'nan':
        before = (math.nan, -452.)
    if fault == 'none':
        after = None
    if fault == 'edge':
        before = after = (-81.05, -452.32)
    if fault == 'wrong_size':
        after = (*AFTER, 129.)
    if fault == 'no_mesh':
        mesh = None
    if fault == 'no_tags':
        mesh = SimpleNamespace(tags=None)
    if fault == 'no_y':
        mesh = SimpleNamespace(tags=[], vertex_y=None)
    if fault == 'water':
        mesh = SimpleNamespace(tags=[WATER_TAG], vertex_y=[128.8], candidates=lambda p: [0],
                               contains=lambda *a: True, height=lambda *a: 128.8)
    if fault in ('upper_only', 'lower_only', 'triple', 'height', 'rim_drop'):
        observe = ascent._ridge_layers

        def layers(walk, p):
            if fault == 'rim_drop' and math.dist(p, AFTER) == pytest.approx(.18):
                return [126.8]
            if p == AFTER:
                return {'upper_only': [128.8], 'lower_only': [126.8], 'triple': [120.7, 126.8, 128.8],
                        'height': [126.8, 130.2]}.get(fault, observe(walk, p))
            return observe(walk, p)

        monkeypatch.setattr(ascent, '_ridge_layers', layers)
    assert ascent.ridge_column(spec, pending, dest, height, total, mesh, before, after) is None
