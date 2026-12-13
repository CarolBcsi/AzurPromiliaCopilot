"""PL11010 needs both an open landing and an unobstructed lower passage."""
import math
from dataclasses import replace

import pytest

from tasks.explore.minigames import cage_route as cage
from tasks.map.control.control import _surface_height
from tasks.map.route.walk import BLOCKED, WalkGrid
from tests.explore.test_minigame_movement import _bridge_session


def _passage(monkeypatch, language='cn'):
    monkeypatch.setattr(cage, 'game_lang', lambda: language)
    ui, stop = _bridge_session()
    base = ui.nav_walk()
    # Include the obstacles on the northern approach and beside the
    # last turn. Keep the shared map intact for the rest of the suite.
    classes = base.classes.copy()
    for x, z in ((-90., 375.), (-88., 373.), (-90., 373.), (-62., 345.), (-60., 345.)):
        i, j = base.cell_of(x, z)
        classes[j, i] = BLOCKED
    walk = WalkGrid(classes, base.cell, base.origin, plane=base.plane)
    walk.walked = base.walked.copy()
    ui.nav_walk = lambda *a: walk
    return ui, stop, walk


@pytest.mark.parametrize('point', [(-91., 354.5), (-91., 354.)])
def test_11010_open_landing_tolerates_the_entire_sampled_drift_ring(monkeypatch, point):
    ui, stop, walk = _passage(monkeypatch)
    mesh = walk.mesh
    original = (-89.6978, 355.0311)
    assert not cage._level_passage_pad(mesh, original, cage._floor(mesh, original))
    y = cage._floor(mesh, point)
    assert min(_surface_height(mesh, tr, point) for tr in mesh.candidates(point, radius=4.)) >= y - 3.
    assert cage._clear_pad(walk, point, y)
    assert cage._clear_flight(ui, stop.target.plane, mesh, ui.minimap.position, point, y)
    for i in range(16):
        angle = math.tau * i / 16
        edge = point[0] + 2.25 * math.sin(angle), point[1] + 2.25 * math.cos(angle)
        floor = cage._floor(mesh, edge)
        assert abs(floor - y) <= 1.25
        assert not ui._nav_target_has_roof(stop.target.plane, edge, height=floor)
        path = cage._walk_in(ui, walk, edge, floor, stop.target)
        assert path and walk.length(edge, path) <= 43.
        assert math.dist(path[-1], stop.position) <= 3.6


@pytest.mark.parametrize('bad', [
    None, 'first_blocked', 'drop', 'roof', 'pad', 'path', 'flight', 'gate', 'hazard', 'shortcut', 'changed',
])
def test_11010_rechecks_both_points_and_never_uses_the_old_cliff(monkeypatch, bad):
    ui, stop, walk = _passage(monkeypatch)
    first, second = cage.PASSAGE_PADS
    if bad == 'first_blocked':
        check = cage._clear_pad
        monkeypatch.setattr(cage, '_clear_pad', lambda w, p, y: p != first and check(w, p, y))
    if bad == 'drop':
        monkeypatch.setattr(cage, '_level_passage_pad', lambda *a: False)
    if bad == 'roof':
        original = ui._nav_target_has_roof
        ui._nav_target_has_roof = lambda plane, p, **kw: p in cage.PASSAGE_PADS or original(plane, p, **kw)
    if bad == 'pad':
        monkeypatch.setattr(cage, '_clear_pad', lambda *a: False)
    if bad == 'path':
        monkeypatch.setattr(cage, '_walk_in', lambda *a: [])
    if bad == 'flight':
        monkeypatch.setattr(cage, '_clear_flight', lambda *a: False)
    if bad == 'gate':
        ui.nav_gate_at = lambda plane, p: p in cage.PASSAGE_PADS
    if bad == 'hazard':
        obstacle = replace(stop.target, position=first)
        monkeypatch.setattr(cage, 'select_targets', lambda *a, **kw: [obstacle])
    if bad == 'shortcut':
        ui._should_fly_shortcut = lambda *a, **kw: False
    if bad == 'changed':
        stop.target = replace(stop.target, spawner=12)
    result = cage.cage_landing(ui, stop)
    if bad not in (None, 'first_blocked'):
        assert result is None
        return
    point, height = result
    assert point == (second if bad else first)
    assert cage._walk_in(ui, walk, point, height, stop.target)


def test_11010_jp_keeps_the_existing_approach(monkeypatch):
    ui, stop, _ = _passage(monkeypatch, 'jp')
    monkeypatch.setattr(cage, '_level_passage_pad', lambda *a: pytest.fail('CN landing on JP'))
    point, height = cage.cage_landing(ui, stop)
    assert point == pytest.approx((-89.70, 355.03), abs=.05)
    assert height == pytest.approx(162.68, abs=.05)
