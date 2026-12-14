"""Reproduce the 19:31 landing beside group 6202 and verify the alternative northern line."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.kibo.plate.asset import KIBO_PLATE_ICON
from module.base.button import get_button
from tasks.explore.minigames import monument, monument_gap as gap, purification_entry
from tasks.explore.minigames.dulu import _flank_clearance
from tests.explore.test_monument_northeast import entry as entry


ORIGIN = (676.564, 1096.729)
FLYING = (671., 1103.)
WALL = (1001.92, 1375.19)
WEST = (986.87, 1376.79)


@pytest.fixture
def flight(entry, monkeypatch):
    ui, board, step = entry
    ui.nav_fly_has_stamina = False
    ui._last_fly_lip_target = None
    ui.collectible_flight_enabled.return_value = ui.nav_fly_allowed.return_value = True
    ui._nav_target_has_roof.return_value = False
    ui._should_fly_shortcut.return_value = True
    ui.minimap.plane = board.spec.plane
    ui.minimap.position = ORIGIN
    monkeypatch.setattr(purification_entry, '_quiet', lambda ui: True)
    monkeypatch.setattr(gap, 'game_lang', lambda: 'cn')
    return ui, board, step


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'shifted', 'mount', 'unknown', 'disabled', 'gate', 'wall', 'roof', 'kibo', 'mesh',
])
def test_pad_needs_the_intact_board_and_a_clear_dry_stopping_area(flight, monkeypatch, bad):
    ui, board, _ = flight
    target = board.spec.to_route_target()
    if bad == 'jp':
        monkeypatch.setattr(gap, 'game_lang', lambda: 'jp')
    if bad == 'other':
        target = gap.minigame_spec(20388).to_route_target()
    if bad == 'shifted':
        target = replace(target, position=WALL)
    if bad in ('mount', 'unknown'):
        ui.nav_fly_has_stamina = True if bad == 'mount' else None
    if bad == 'disabled':
        ui.collectible_flight_enabled.return_value = False
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: math.dist(p, gap.NORTH_PAD) >= 2.5 and p != target.position
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'roof':
        ui._nav_target_has_roof.return_value = True
    if bad == 'kibo':
        monkeypatch.setattr(gap, 'select_targets', lambda *a, **k: [Mock(position=(990., 1378.))])
    if bad == 'mesh':
        ui.nav_walk.side_effect = None
        ui.nav_walk.return_value = None
    pad = gap.monument_target(ui, target)
    if bad:
        assert pad is target
    else:
        assert pad.key == target.key and pad.position == gap.NORTH_PAD
        assert pad.height == pytest.approx(171.805, abs=.01)
        assert _flank_clearance(ORIGIN, target.position, [gap._SOUTH]) < 1.
        assert _flank_clearance(ORIGIN, pad.position, [gap._SOUTH]) > 11.
        assert _flank_clearance(FLYING, pad.position, [gap._SOUTH]) > 11.
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'via', 'plane', 'unknown', 'unsafe_chord', 'east', 'gate', 'too_close', 'short', 'stale',
    'drift', 'locked', 'mounted', 'frozen', 'stamina', 'overrun', 'changed_stop', 'other_target',
])
def test_verify_the_actual_departure_before_the_flight(flight, bad):
    ui, board, _ = flight
    target = gap.monument_target(ui, board.spec.to_route_target())
    stop = SimpleNamespace(position=target.position, target=target, kind='minigame')
    if bad == 'plane':
        ui.minimap.plane = 100000
    if bad == 'unknown':
        ui.minimap.position = None
    if bad == 'unsafe_chord':
        ui.minimap.position = (916., 1297.)
    if bad == 'east':
        ui.minimap.position = (1100., 1300.)
    if bad == 'gate':
        ui.nav_flight_clear_of_gates.side_effect = lambda plane, a, b: a != ORIGIN
    if bad == 'too_close':
        ui.minimap.position = (952., 1346.)
    if bad == 'short':
        ui._should_fly_shortcut.return_value = False
    if bad in ('stale', 'drift'):
        update = ui.minimap.update.side_effect

        def altered(*a, **k):
            fix = update(*a, **k)
            fix.local = bad != 'stale'
            if bad == 'drift':
                fix.position = ORIGIN[0] + (ui.tick % 2)*.5, ORIGIN[1]
            return fix

        ui.minimap.update.side_effect = altered
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True
    if bad == 'mounted':
        ui.is_mounted.return_value = True
    if bad == 'frozen':
        ui.loop.side_effect = lambda **kw: range(6)
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'overrun':
        ui.nav_gate_at.side_effect = lambda plane, p: 4.9 <= math.dist(gap.NORTH_PAD, p) <= 5.3
    if bad == 'changed_stop':
        stop.position = WALL
    if bad == 'other_target':
        stop.target = replace(target, ref=20388)
    assert gap.monument_flight(ui, stop, [WALL] if bad == 'via' else []) is (not bad)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'weak_first', 'global_only', 'short', 'frozen', 'lost_after', 'wrong_node', 'other_plane', 'inactive',
    'shifted', 'gate', 'stale_height', 'low_hp', 'wild', 'locked', 'bad_lane', 'replayed_candidate',
])
def test_215620_wait_out_the_global_search_then_require_two_new_local_views(flight, bad):
    ui, board, _ = flight
    target = gap.monument_target(ui, board.spec.to_route_target())
    stop = SimpleNamespace(position=target.position, target=target, kind='minigame')
    node = gap.Teleport.instances[1010010]
    ui.teleports_activated = set() if bad == 'inactive' else {node}
    ui.minimap.position = ORIGIN if bad != 'wrong_node' else (678., 1096.6)
    ui.nav_height_here.return_value = 171.9 if bad == 'stale_height' else None
    ui.hp_ratio.return_value = .35 if bad == 'low_hp' else 1.
    ui.nav_gate_at.side_effect = lambda plane, q: bad == 'gate' and math.dist(q, ORIGIN) < 1.
    if bad == 'bad_lane':
        ui.nav_flight_clear_of_gates.side_effect = lambda plane, a, b: b != gap.NORTH_PAD or a == gap.NORTH_PAD
    if bad == 'wild':
        ui.field_kibo_plates.return_value = [object()]
    ui.is_field_locked_on.side_effect = lambda: bad == 'locked' and ui.tick == 2
    frames = [
        (None, False, 0., 0.),
        ((676.79, 1096.58), False, .804, .63),
        ((676.78, 1096.58), True, .815, .62),
        ((676.79, 1096.59), True, .812, .63),
    ]
    if bad == 'weak_first':
        frames[0] = ((676.79, 1096.59), True, .75, .74)
    if bad == 'lost_after':
        frames.insert(3, frames[0])
    if bad == 'global_only':
        frames = frames[:2]
    if bad == 'short':
        frames.pop()
    if bad == 'shifted':
        frames[1] = ((677.6, 1096.6), False, .83, .67)

    def observe(*args, **kwargs):
        point, local, sim, inlier = frames[ui.tick]
        return SimpleNamespace(plane=100000 if bad == 'other_plane' else 101000,
                               position=point, local=local, similarity=sim, inlier=inlier)

    def views(**kwargs):
        for ui.tick in range(len(frames)):
            index = 1 if bad == 'replayed_candidate' and ui.tick == 3 else ui.tick
            ui.device.image[120:240, 240:420] = 67 if bad == 'frozen' else index*41
            yield

    ui.minimap.update.side_effect = observe
    ui.loop.side_effect = views
    ok = bad in (None, 'weak_first')
    assert gap.monument_flight(ui, stop, []) is ok
    assert ui._should_fly_shortcut.call_count == int(ok)
    if ok:
        assert ui.minimap.update.call_count == 4
    ui.nav_height_set.assert_not_called()
    ui.device.click.assert_not_called()
    ui.joystick_hold.assert_not_called()


@pytest.mark.parametrize('here', [WALL, (1002.5, 1375.3), (1003.63, 1375.84), (1003.53, 1377.66)])
def test_surveyed_east_wall_cannot_fall_back_to_the_south_run(entry, here):
    ui, board, step = entry
    ui.minimap.position = here
    assert not board._pose(step, monument.START)
    assert not ui.steps
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('here', [(984.5, 1374.3), (1002.5, 1373.9), (998.5, 1381.72)])
def test_unrelated_landing_keeps_the_normal_review_channel(entry, here):
    ui, board, step = entry
    ui.minimap.position = here
    assert gap.start_from_east(board, step) is None
    assert not ui.steps


@pytest.mark.parametrize('offset', [(0., 0.), (1.7, 1.7), (-1.6, -.95), (.55, -.3)])
@pytest.mark.parametrize('yaw,coast', [(0., 0.), (5., .15), (-5., .24)])
def test_verified_northern_lane_ends_at_the_single_start_row(entry, offset, yaw, coast):
    ui, board, step = entry
    origin = tuple(x+y for x, y in zip(gap.NORTH_PAD, offset))
    ui.minimap.position = origin
    ui.error, ui.coast = yaw, coast
    assert board._pose(step, monument.START)
    assert len(ui.steps) <= 14
    assert all(math.dist(p, gap._SOUTH) >= 7. for p in (origin, *ui.steps))
    assert all(math.dist(p, t[:2]) >= 1.4 for p in ui.steps for t in board.tablets)
    assert 1. <= math.dist(ui.steps[-1], step['box_pos'][:2]) <= 2.35
    ui.device.click.assert_called_once_with('start')


@pytest.mark.parametrize('bad', [None, 'question', 'colour', 'card', 'off_axis', 'level', 'name', 'shape'])
def test_234745_gold_warning_over_a_large_card_and_two_text_lines(bad):
    a = np.zeros((720, 1280, 3), np.uint8)
    if bad != 'question':
        gold = (252, 206, 93) if bad != 'colour' else (252, 54, 35)
        cv2.ellipse(a, (744, 187), (6, 6), 0, 185, 445, gold, 3)
        cv2.line(a, (744, 193), (744, 199), gold, 3)
        cv2.circle(a, (744, 203), 2, gold, -1)
    if bad != 'card':
        icon = cv2.resize(get_button(KIBO_PLATE_ICON).templates[0].image, (19, 19))
        x = 814 if bad == 'off_axis' else 758
        a[212:231, x-9:x+10] = icon
    if bad != 'level':
        a[218:224, 720:744:4] = 220
    if bad != 'name':
        a[229:236, 724:748:4] = 230
    assert gap._alert_plate(a[:540] if bad == 'shape' else a) is (bad is None)


@pytest.mark.parametrize('yaw,coast', [(0., 0.), (5., .15), (-5., .24)])
def test_234734_west_landing_avoids_the_alert_and_preserves_the_east_stance(entry, yaw, coast):
    ui, board, step = entry
    ui.minimap.position = WEST
    ui.error, ui.coast = yaw, coast
    assert board._pose(step, monument.START)
    assert ui.steps[0][1] < WEST[1] and len(ui.steps) <= 14
    for start, end in zip([WEST, *ui.steps], ui.steps):
        for p in (start, *gap._samples(start, end, .1)):
            assert math.dist(p, (988.7, 1376.6)) > 1.7
            assert math.dist(p, (989.43, 1375.86)) > 2.
            assert math.dist(p, gap._SOUTH) >= 7.
            assert all(math.dist(p, t[:2]) >= 1.4 for t in board.tablets)
    assert math.dist(ui.steps[-1], gap._NORTHEAST[-1]) <= .8
    ui.device.click.assert_called_once_with('start')


@pytest.mark.parametrize('bad', ['alert', 'bar', 'wild', 'special', 'locked', 'hp', 'gate', 'height'])
def test_234749_hazard_during_northern_approach_never_allows_another_pulse(entry, monkeypatch, bad):
    ui, board, step = entry
    ui.minimap.position = WEST
    monkeypatch.setattr(gap, '_alert_plate', lambda _: bad == 'alert' and len(ui.steps) == 2)
    monkeypatch.setattr(gap, 'enemy_bars', lambda _: [1] if ui.tick < 1 or bad == 'bar' and len(ui.steps) == 2 else [])
    ui.is_field_locked_on.side_effect = lambda: bad == 'locked' and len(ui.steps) == 2
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'special' and len(ui.steps) == 2 else None
    ui.field_kibo_plates.side_effect = lambda: [object()] if bad == 'wild' and len(ui.steps) == 2 else []
    ui.hp_ratio.side_effect = lambda: .82 if bad == 'hp' and len(ui.steps) == 2 else .831
    ui.nav_gate_at.side_effect = lambda *a: bad == 'gate' and len(ui.steps) == 2
    ui.nav_height_here.side_effect = lambda p: 166. if bad == 'height' and len(ui.steps) == 2 else 171.915
    assert board._pose(step, monument.START) is False
    assert len(ui.steps) == 2
    ui.device.click.assert_not_called()
    ui.joystick.jump.assert_not_called()
