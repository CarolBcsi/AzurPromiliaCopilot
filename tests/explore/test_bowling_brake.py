"""Reproduce the two releases at PL20203 without treating a movement command as arrival."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import bowling, bowling_brake as brake, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, Waypoint
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.walk import load_walk

TRACE = (
    (29.691, 393.4, 293.2), (30.345, 393.3, 293.2), (30.813, 393.3, 293.1), (31.340, 393.3, 292.3),
    (32.104, 393.2, 292.2), (32.679, 393.2, 291.3), (33.330, 393.2, 290.5), (34.056, 392.5, 289.8),
)


def _session(monkeypatch):
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_walk.side_effect = load_walk
    ui.minimap.position = (399.1, 302.06)
    ui._has_nav_context.return_value = ui.is_in_main.return_value = True
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_gate_at.return_value = False
    for fn in ('appear', 'is_mounted', 'is_flying', 'is_field_combat', 'is_auto_fighting', 'is_combo',
               '_mg_is_challenge_hud'):
        getattr(ui, fn).return_value = False
    monkeypatch.setattr(brake, 'game_lang', lambda: 'cn')
    return ui, minigame_spec(20203), load_walk(101000)


def _first_release(point, age):
    wp = Waypoint(point, speed='walk', threshold=.4, timeout=9.5, precise=True)
    controller = GotoController(wp, end=True, camera=55.)
    for t, x, y in TRACE:
        if controller.step((x, y), t, age=age).action == 'release':
            return y
    return None


@pytest.mark.parametrize('age', [.12, .22, .35, .48])
def test_001132_coast_brakes_before_reversing_into_the_sign(monkeypatch, age):
    ui, spec, walk = _session(monkeypatch)
    point = brake.brake_point(ui, spec, walk, brake.NORTH, brake.WEST)
    assert point == pytest.approx((393.259, 291.179), abs=.002)
    assert _first_release(brake.WEST, age) == 291.3
    assert _first_release(point, age) == 292.3
    assert math.dist(point, brake.WEST) == pytest.approx(.7, abs=.001)
    assert math.dist(point, brake.SIGN[:2]) > 1.3 and math.dist(point, brake.ANIMAL[:2]) > 2.7
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'previous', 'earlier', 'first', 'layout', 'gate', 'wall', 'reverse', 'link',
    'height', 'special', 'wild', 'plate', 'enemy', 'combat', 'fly', 'popup', 'overlay',
])
def test_keep_other_approaches_and_reject_every_unsafe_strip(monkeypatch, bad):
    ui, spec, walk = _session(monkeypatch)
    p = {'previous': (393.97, 293.86), 'earlier': (394.87, 293.13)}.get(bad, brake.NORTH)
    stand = (394.1, 293.8) if bad == 'first' else brake.WEST
    if bad == 'other':
        spec = minigame_spec(20009)
    if bad == 'jp':
        monkeypatch.setattr(brake, 'game_lang', lambda: 'jp')
    if bad == 'layout':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, pos: 290.6 <= pos[1] <= 291.
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'reverse':
        ui.nav_flight_clear_of_gates.side_effect = lambda _, start, end: start[1] > end[1]
    if bad == 'link':
        monkeypatch.setattr(walk.mesh, 'route', lambda a, b, **kw: SimpleNamespace(
            status='mesh', points=[LinkPoint(*b, 'jump')]))
    if bad == 'height':
        monkeypatch.setattr(brake, '_floor', lambda *args: 198.5)
    if bad == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'wild':
        ui.field_kibo_plates.return_value = [1]
    if bad == 'plate':
        monkeypatch.setattr(brake, '_close_plate', lambda _: True)
    if bad == 'enemy':
        monkeypatch.setattr(brake, 'enemy_bars', lambda _: [1])
    if bad == 'combat':
        ui.is_field_combat.return_value = True
    if bad == 'fly':
        ui.is_flying.return_value = True
    if bad == 'popup':
        ui.appear.return_value = True
    if bad == 'overlay':
        ui._mg_is_challenge_hud.return_value = True
    result = brake.brake_point(ui, spec, walk, p, stand)
    assert result == (stand if bad in ('other', 'jp', 'previous', 'earlier', 'first') else None)


@pytest.mark.parametrize('bad', [
    None, 'east', 'too_far', 'one', 'missing', 'changed', 'after_gate', 'after_plate', 'after_move',
])
def test_still_requires_two_western_rows_and_never_chases_the_coast(monkeypatch, bad):
    ui, spec, walk = _session(monkeypatch)
    goal = brake.brake_point(ui, spec, walk, brake.NORTH, brake.WEST)
    reads = []
    ui.loop.side_effect = lambda **kw: range(1 if bad == 'one' and kw.get('timeout') == (5., 3) else 2)

    def move(plane, target, **kw):
        assert plane == 101000 and not kw['allow_fly'] and kw['speed'] == 'walk'
        if ui._mg_move_to.call_count == 1:
            ui.minimap.position = brake.NORTH
        else:
            assert kw['threshold'] == .4 and target[:2] == goal
            ui.minimap.position = {
                'east': (393.98, 290.7), 'too_far': (394.04, 291.22),
            }.get(bad, (393.23, 290.55))
        return True

    def update(*a, **k):
        pos = (393.55, 290.88) if reads and bad == 'after_move' else ui.minimap.position
        return SimpleNamespace(position=pos, local=True, plane=101000, camera=None, similarity=.98, inlier=.67)

    def read(image):
        label = '奇波变身' if not reads or bad != 'changed' else '变身详情'
        reads.append(label)
        if bad == 'after_gate':
            ui.nav_gate_at.return_value = True
        if bad == 'after_plate':
            ui.field_kibo_plates.return_value = [1]
        return [] if bad == 'missing' else [SimpleNamespace(ocr_text=label, center=(825, 364), button='transform')]

    ui._mg_move_to.side_effect = move
    ui.minimap.update.side_effect = update
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', read)
    assert bowling._pasture_entry(ui, spec, brake.SIGN) is (bad is None)
    if bad is None:
        assert reads == ['奇波变身', '奇波变身']
        ui.device.click.assert_called_once_with('transform')
    else:
        ui.device.click.assert_not_called()
    ui.camera_set.assert_not_called()
    assert ui._mg_move_to.call_count == 2
