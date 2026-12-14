"""Reproduce the 19:00:12 PL11010 height drift with the real lower-passage mesh."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import cage_doorway as door, cage_route as route
from tasks.map.route.navmesh import LinkPoint
from tests.explore.test_cage_passage_bend import _session

START = (-89.5178, 353.5694)
BEND = (-86.04, 354.94)
ARRIVAL = (-77.04, 352.22)
EXIT = (-65.2, 343.6)
# Recorded minimap positions from the last turn. Off-mesh fixes caused
# the height tracker to follow an extrapolated slope to 165.05m.
DETOUR = (
    BEND, (-86., 354.3), (-85.4, 354.2), (-85.3, 353.6), (-85.3, 353.5), (-84.7, 353.4),
    (-84.6, 352.9), (-84., 352.9), (-84., 352.8), (-83.9, 352.2), (-83.9, 351.6),
    (-83.3, 351.4), (-83.3, 350.8), (-83.3, 350.7), (-83.2, 350.1), (-83.2, 350.),
    (-82.6, 349.4), (-82.5, 349.3), (-81.3, 348.6), (-81.1, 347.9), (-79.7, 348.1),
    (-78.4, 349.9), (-77.7, 350.1), (-77., 350.9), (-76.9, 351.5), (-76.8, 351.5),
    (-76.5, 351.5), (-76.9, 351.6), (-77., 352.2), ARRIVAL,
)


def _update(ui, p, track=False):
    ui.minimap.position = p
    fix = SimpleNamespace(plane=100000, position=p, local=True, similarity=.97, inlier=.67, camera=175.)
    ui.minimap.result = fix
    if track:
        ui.nav_height_track(p)
    return fix


def _setup(monkeypatch, bad=None):
    ui, stop = _session(monkeypatch)
    _update(ui, START)
    ui.nav_height_set(route._floor(ui.nav_walk().mesh, START), START)
    ui.nav_interrupted = lambda: 'stop' if bad == 'interrupt' else ''
    ui.is_locked_on = lambda *_: bad == 'locked'
    ui.at_first = False

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(1 if bad == 'one' else 2):
            ui.index = i
            ui.device.image[120:240, 318:450] = 62 if bad == 'frozen' else 42 + i*90
            if i:
                if bad == 'enemy':
                    monkeypatch.setattr(door, 'enemy_bars', lambda _: [1])
                if bad == 'wild':
                    ui.field_kibo_plates = lambda: [1]
                if bad == 'special':
                    ui.field_special_kibo = lambda: 'special'
                if bad == 'popup':
                    ui.appear = lambda *a: True
                if bad == 'held':
                    ui.joystick.is_down = True
                if bad == 'combat':
                    ui.is_field_combat = lambda: True
                if bad == 'riding':
                    ui.is_mounted = lambda: True
                if bad == 'flight':
                    ui.is_flying = lambda: True
                if bad == 'near':
                    monkeypatch.setattr(door, '_close_plate', lambda _: True)
            yield

    def read(image, rotation):
        assert not rotation
        if ui.at_first:
            return _update(ui, BEND, track=True)
        p = (-77.05, 352.22)
        if ui.index:
            p = {'drift': (-77.27, 352.22), 'moved': (-76., 351.5)}.get(bad, ARRIVAL)
        fix = _update(ui, p)
        if ui.index:
            if bad == 'global':
                fix.local = False
            if bad == 'plane':
                fix.plane = 101000
            if bad == 'low':
                fix.inlier = .49
            if bad == 'camera':
                fix.camera = 162.
            if bad == 'lost':
                fix.position = None
            if bad == 'old_frame':
                ui.device.image = image.copy()
        return fix

    ui.loop = frames
    ui.minimap.update = read
    return ui, stop


def _drift(ui):
    ui.nav_height_set(161.974, BEND)
    for p in DETOUR:
        fix = _update(ui, p, track=True)
    assert ui.nav_height_here(ARRIVAL) == pytest.approx(165.048, abs=.02)
    return fix


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'stale', 'floor', 'roof', 'valley', 'nan', 'nearby', 'old_height', 'link',
    'one', 'frozen', 'enemy', 'wild', 'special', 'locked', 'near', 'popup', 'combat', 'held',
    'riding', 'flight', 'interrupt', 'drift', 'moved', 'global', 'plane', 'low', 'camera', 'lost', 'old_frame',
    'gate', 'return', 'outgoing', 'blocked', 'detour',
])
def test_11010_only_a_known_extrapolation_can_be_replaced(monkeypatch, bad):
    ui, stop = _setup(monkeypatch, bad)
    target, walk = stop.target, ui.nav_walk()
    fix = _drift(ui)
    following = EXIT
    if bad == 'jp':
        monkeypatch.setattr(door, 'game_lang', lambda: 'jp')
    if bad == 'other':
        target = replace(target, ref=11004)
    if bad == 'stale':
        target = replace(target, height=165.)
    if bad in ('floor', 'roof', 'valley', 'nan', 'nearby'):
        ui.nav_height_set({'floor': 161.925, 'roof': 190.6, 'valley': 139.2,
                           'nan': float('nan'), 'nearby': 165.23}[bad], ARRIVAL)
    if bad == 'old_height':
        ui.nav_height_at = BEND
    if bad == 'link':
        following = LinkPoint(*EXIT, 'drop')
    if bad == 'gate':
        ui.nav_gate_at = lambda _, p: p == ARRIVAL
    if bad in ('return', 'outgoing'):
        ui.nav_flight_clear_of_gates = lambda _, a, b: (a, b) != (
            (EXIT, ARRIVAL) if bad == 'return' else (ARRIVAL, EXIT))
    if bad == 'blocked':
        monkeypatch.setattr(walk, 'line', lambda *args: SimpleNamespace(is_blocked=True))
    if bad == 'detour':
        monkeypatch.setattr(walk.mesh, 'route', lambda *args, **kw: SimpleNamespace(status='mesh', points=[BEND, EXIT]))
    ui.nav_height_set = Mock(wraps=ui.nav_height_set)
    actual = door.recheck_doorway(ui, target, walk, BEND, 161.974, fix, following)
    if bad:
        assert actual is None
        ui.nav_height_set.assert_not_called()
    else:
        assert actual[0] == ARRIVAL and actual[1] == pytest.approx(161.925, abs=.01)
        ui.nav_height_set.assert_called_once_with(actual[1], ARRIVAL)
    ui.joystick.steer.assert_not_called()
    ui.device.click.assert_not_called()


def test_11010_resume_only_after_rechecking_the_actual_second_bend(monkeypatch):
    ui, stop = _setup(monkeypatch)
    visited = []

    def walk(wp, end):
        assert end and wp.speed == 'walk' and wp.precise
        visited.append(wp.position)
        ui.at_first = wp.position == route.PASSAGE_BENDS[0]
        if ui.at_first:
            _update(ui, BEND, track=True)
            return ['brake_at_passage']
        if wp.position == route.PASSAGE_BENDS[1]:
            _drift(ui)
        else:
            if wp.position == EXIT:
                assert ui.nav_height_here(ARRIVAL) == pytest.approx(161.925, abs=.01)
            for p in route._samples(ui.minimap.position, wp.position, 1.):
                _update(ui, p, track=True)
        return ['arrive']

    ui._goto = walk
    assert route.walk_to_covered_cage(ui, stop) == 'arrive'
    assert visited[:3] == [*route.PASSAGE_BENDS, EXIT]
    assert ui.nav_height_here(ui.minimap.position) == pytest.approx(164.556, abs=.2)
