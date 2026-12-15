"""Replay the 14:33 and 16:57 PL11010 first bend without loosening either waypoint."""
import math
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest

from tasks.explore.minigames import cage_route as cage
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk

ORIGIN = (-89.54358863496574, 354.2151962186158)
FIRST, DOOR = (-85.91, 354.51), (-77.11, 352.19)
OLD = (-86.61, 354.27)
EAST = (-85.3, 354.9)
NORTH = (-85.3, 355.)


def _session(monkeypatch):
    ui = WorldMinigames.__new__(WorldMinigames)
    target = minigame_spec(11010).to_route_target()
    ui.minimap = SimpleNamespace(plane=100000, position=ORIGIN)
    ui.nav_walk = lambda *a: load_walk(100000)
    ui.nav_gates_closed = lambda _: []
    ui.nav_height_set(cage._floor(ui.nav_walk().mesh, ORIGIN), ORIGIN)
    ui.is_in_main = lambda: True
    ui.appear = lambda *a: False
    ui.is_flying = ui.is_mounted = ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.joystick = MagicMock()
    ui.joystick.is_down = False
    ui.device = Mock()
    ui.device.image = np.full((720, 1280, 3), 34, np.uint8)
    monkeypatch.setattr(cage, 'game_lang', lambda: 'cn')
    return ui, RouteStop(target.position, 'minigame', target=target)


def _observe(ui, p):
    ui.minimap.position = p
    ui.nav_height_track(p)
    ui.minimap.result = SimpleNamespace(position=p, plane=100000, local=True, similarity=.962, inlier=.57)
    return ui.minimap.result


@pytest.mark.parametrize('point,ok', [
    (OLD, False), ((-86.2, 353.6), False), ((-86., 353.6), False),
    # 07:50:48: the brake stopped .55 m past the bend at (-85.4, 354.3), on the bridge, with a straight
    # walk to the doorway. Its routes only turn at the bend corner itself.
    ((-85.4, 354.2), True), ((-85.3, 354.3), True),
    (EAST, True), (NORTH, True), ((-85.4, 355.1), True),
    ((-86.7, 355.1), True), ((-86.8, 354.9), True),
    ((-86.8, 354.3), False), ((-85.4, 355.5), False), ((-86.15, 353.6), False),
])
def test_11010_measured_bend_needs_inbound_and_outbound_clearance(monkeypatch, point, ok):
    ui, stop = _session(monkeypatch)
    walk, h = ui.nav_walk(), ui.nav_height
    fix = _observe(ui, point)
    assert cage._passage_neighbour(ui, walk, stop.target, ORIGIN, h, fix) is ok
    if point == OLD:
        assert math.dist(point, FIRST) < .75 and walk.line(point, DOOR).is_blocked
    if point == EAST:
        assert cage._floor(walk.mesh, point) is None
        assert ui.nav_height_here(point) == pytest.approx(161.956, abs=.02)
        ui.nav_height_set(140.627, point)
        assert not cage._passage_neighbour(ui, walk, stop.target, ORIGIN, h, fix)


@pytest.mark.parametrize('bad', [
    'from', 'to', 'back', 'reverse', 'detour', 'link', 'old_height', 'unknown', 'gate', 'different',
])
def test_even_one_interrupted_segment_vetoes_the_neighbour(monkeypatch, bad):
    ui, stop = _session(monkeypatch)
    walk, h = ui.nav_walk(), ui.nav_height
    fix = _observe(ui, EAST)
    blocked = {'from': (ORIGIN, EAST), 'to': (EAST, DOOR), 'back': (EAST, ORIGIN),
               'reverse': (DOOR, EAST)}.get(bad)
    ui.nav_flight_clear_of_gates = lambda plane, a, b: (a, b) != blocked
    if bad == 'gate':
        ui.nav_gate_at = lambda plane, p: p == EAST
    if bad == 'old_height':
        ui.nav_height_set(140.66, EAST)
    if bad == 'unknown':
        ui.nav_height = None
    if bad == 'different':
        fix.plane = 101000
    if bad in ('detour', 'link'):
        real = walk.mesh.route

        def altered(a, b, **kw):
            route = real(a, b, **kw)
            if a == DOOR and b == EAST:
                route.points.insert(0, SimpleNamespace(kind='drop') if bad == 'link' else (-83.5, 356.))
            return route

        monkeypatch.setattr(walk.mesh, 'route', altered)
    assert not cage._passage_neighbour(ui, walk, stop.target, ORIGIN, h, fix)


@pytest.mark.parametrize('bad', [
    None, 'single', 'frozen', 'blocked_after', 'drift', 'poor', 'lost', 'plate', 'special', 'enemy',
    'combat', 'fly', 'riding', 'held', 'popup', 'moved', 'gate', 'height', 'late_timeout',
])
def test_brake_is_not_arrival_and_only_two_fresh_stops_can_continue(monkeypatch, bad):
    ui, stop = _session(monkeypatch)
    visited = []

    def walk(wp, end):
        assert end and wp.precise and wp.speed == 'walk'
        visited.append(wp.position)
        brakes = [fn for fn in wp.expected_end if fn.__name__ == 'brake_at_passage']
        if wp.position == FIRST:
            assert wp.threshold == .4 and len(brakes) == 1
            brake, = brakes
            assert not brake()
            for p in (OLD, (-86.2, 353.6), (-86., 353.6), (-86.8, 354.3)):
                _observe(ui, p)
                assert not brake()
            _observe(ui, EAST)
            assert brake()
            return ['brake_at_passage']
        assert not brakes
        if wp.position == DOOR:
            assert wp.threshold == .4 and ui.minimap.position == (-85.4, 355.1)
            if bad == 'late_timeout':
                return ['timeout']
        for p in cage._samples(ui.minimap.position, wp.position, 1.):
            _observe(ui, p)
        return ['arrive']

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(1 if bad == 'single' else 2):
            ui.index = i
            ui.device.image[120:230, 360:470] = 50 if bad == 'frozen' else 75*i
            if i:
                if bad == 'combat':
                    ui.is_field_combat = lambda: True
                if bad == 'fly':
                    ui.is_flying = lambda: True
                if bad == 'riding':
                    ui.nav_riding = True
                if bad == 'held':
                    ui.joystick.is_down = True
                if bad == 'popup':
                    ui.appear = lambda *args: True
                if bad == 'plate':
                    ui.field_kibo_plates = lambda: [1]
                if bad == 'special':
                    ui.field_special_kibo = lambda: 'rare'
                if bad == 'enemy':
                    monkeypatch.setattr(cage, 'enemy_bars', lambda _: [1])
                if bad == 'gate':
                    ui.nav_flight_clear_of_gates = lambda *a: False
            yield

    def fix(image, rotation):
        assert not rotation
        p = NORTH if ui.index == 0 else {
            'blocked_after': OLD, 'drift': (-86.7, 355.1), 'moved': (-84., 354.),
        }.get(bad, (-85.4, 355.1))
        observed = _observe(ui, p)
        if ui.index:
            if bad == 'poor':
                observed.inlier = .45
            if bad == 'lost':
                observed.local = False
            if bad == 'height':
                ui.nav_height_set(140.3, p)
        return observed

    ui.loop = frames
    ui.minimap.update = fix
    ui._goto = walk
    assert cage.walk_to_covered_cage(ui, stop) == ('arrive' if bad is None else
                                                  'timeout' if bad == 'late_timeout' else 'stuck')
    if bad and bad != 'late_timeout':
        assert visited == [FIRST]
    else:
        assert visited[:2] == [FIRST, DOOR]
    ui.device.click.assert_not_called()
    ui.joystick.steer.assert_not_called()
