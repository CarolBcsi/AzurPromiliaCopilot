"""Reproduce the PL20002 west approach and its original path through the first animal."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import dulu, dulu_west as west, escort
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED

START = (392.37, 410.08)


@pytest.fixture
def field(monkeypatch):
    ui = Mock()
    spec = minigame_spec(20002)
    ui._has_nav_context.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_walk.side_effect = load_walk
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.minimap.position = START
    ui.fix = SimpleNamespace(plane=spec.plane, position=START, local=True, similarity=.95, inlier=.66)
    ui.minimap.update.return_value = ui.fix
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    for fn in (ui.appear, ui.nav_gate_at, ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_auto_fighting,
               ui.is_combo, ui.is_field_locked_on, ui.budget.reached):
        fn.return_value = False
    ui.views = [35, 115]

    def frames(**kw):
        assert not kw['skip_first']
        for value in ui.views:
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 280:350] = value
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(west, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(west, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(west, '_close_plate', lambda _: False)
    monkeypatch.setattr(west, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(west, 'escort_hud', lambda _: True)
    monkeypatch.setattr(escort, '_herd_count', Mock(return_value=0))
    yield ui, spec
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _route(walk, start, end, radius):
    levels = _floor(walk.mesh, start), _floor(walk.mesh, end)
    plan = walk.plan(start, end, radius=radius, heights=levels)
    return list(zip([start, *plan.points], plan.points))


@pytest.mark.parametrize('start', [START, (393.7, 410.2), (393.2, 409.1), (392.4, 410.)])
def test_northern_turn_stays_outside_all_three_flight_zones(field, start):
    ui, spec = field
    walk = load_walk(spec.plane)
    herd = [p[:2] for p in west.HERD]
    ui.fix.position = start
    batch = west.west_approach(ui, spec, west.HERD, west.PEN, ui.budget)
    assert [p[:2] for p, _ in batch] == [west.TURN, west.REAR]
    assert not dulu._lineup(west.REAR, herd[0], west.PEN)
    assert math.dist(west.REAR, herd[0]) > 9.
    for point, radius in batch:
        legs = _route(walk, start, point[:2], radius)
        assert min(dulu._flank_clearance(a, b, herd) for a, b in legs) >= 7.5
        assert all(west._dry_lane(ui, walk, a, b) for a, b in legs)
        assert point[2] == pytest.approx(_floor(walk.mesh, point[:2]))
        start = point[:2]


def test_nominal_west_flank_cut_the_corner_at_145821(field):
    _, spec = field
    walk = load_walk(spec.plane)
    herd = [p[:2] for p in west.HERD]
    old, _ = escort.herd_approach(START, west.HERD[0], west.PEN, herd)
    assert math.dist(old[:2], (379.43, 423.31)) < .02
    assert dulu._flank_clearance(START, old[:2], herd) > 8.
    assert min(dulu._flank_clearance(a, b, herd) for a, b in _route(walk, START, old[:2], 2.)) < 6.
    assert _floor(walk.mesh, (387.31, 436.44)) is None


@pytest.mark.parametrize('bad', [
    'other', 'stale', 'jp', 'order', 'pen', 'no_nav', 'global', 'weak', 'wrong_plane', 'away', 'single',
    'frozen', 'lost_hud', 'plate', 'rare', 'close', 'enemy', 'hp', 'combat', 'mount', 'held_lock', 'popup',
    'time', 'gate', 'wall', 'counter', 'no_mesh', 'detour', 'link', 'cliff', 'spawn',
])
def test_only_verified_routes_are_passed_to_the_existing_sprint(field, monkeypatch, bad):
    ui, spec = field
    ordered, pen = west.HERD, west.PEN
    if bad == 'other':
        spec = minigame_spec(12054)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'jp':
        monkeypatch.setattr(west, 'game_lang', lambda: 'jp')
    if bad == 'order':
        ordered = tuple(reversed(ordered))
    if bad == 'pen':
        pen = spec.pos
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'global':
        ui.fix.local = False
    if bad == 'weak':
        ui.fix.inlier = .38
    if bad == 'wrong_plane':
        ui.fix.plane = 100000
    if bad == 'away':
        ui.fix.position = west.REAR
    if bad == 'single':
        ui.views = [80]
    if bad == 'frozen':
        ui.views = [60, 61]
    if bad == 'lost_hud':
        monkeypatch.setattr(west, 'escort_hud', lambda _: False)
    if bad == 'plate':
        ui.field_kibo_plates.side_effect = [[], ['wild']]
    if bad == 'rare':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'close':
        monkeypatch.setattr(west, '_close_plate', lambda _: True)
    if bad == 'enemy':
        monkeypatch.setattr(west, 'enemy_bars', lambda _: [1])
    if bad == 'hp':
        ui.hp_ratio.return_value = .7
    if bad == 'combat':
        ui.is_field_combat.return_value = True
    if bad == 'mount':
        ui.is_mounted.return_value = True
    if bad == 'held_lock':
        ui.is_field_locked_on.return_value = True
    if bad == 'popup':
        ui.appear.return_value = True
    if bad == 'time':
        ui.budget.reached.return_value = True
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, p: math.dist(p, west.TURN) <= .1
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'counter':
        escort._herd_count.side_effect = [0, 1]
    if bad == 'no_mesh':
        ui.nav_walk.side_effect = lambda _: None
    if bad in ('detour', 'link'):
        point = west.HERD[0][:2] if bad == 'detour' else LinkPoint(405., 415., 'jump')
        monkeypatch.setattr(load_walk(spec.plane), 'plan', lambda *a, **k: SimpleNamespace(
            status='mesh', points=[point, west.TURN]))
    if bad == 'cliff':
        monkeypatch.setattr(west, '_floor', lambda *a: None)
    if bad == 'spawn':
        monkeypatch.setattr(west, 'select_targets', lambda *a, **k: [SimpleNamespace(position=west.REAR)])
    assert west.west_approach(ui, spec, ordered, pen, ui.budget) is None
    ui._mg_sprint_batch.assert_not_called()


@pytest.mark.parametrize('bad', [False, True])
def test_only_the_first_20002_leg_uses_the_detour_and_keeps_delivery_checks(field, monkeypatch, bad):
    ui, spec = field
    ui._mg_move_to.return_value = ui._mg_sprint_batch.return_value = True
    ui._mg_trigger_prompt.return_value = '对话'
    if bad:
        ui.field_special_kibo.return_value = 'rare'
    monkeypatch.setattr(escort, '_start_herd', lambda *a: True)
    monkeypatch.setattr(escort, 'escort_hud', lambda _: True)
    monkeypatch.setattr(escort, 'drive_dulu', Mock(return_value=False))
    assert escort.dulu_herding(ui, spec) == FAILED
    if bad:
        ui._mg_sprint_batch.assert_not_called()
        escort.drive_dulu.assert_not_called()
    else:
        assert [p[:2] for p, _ in ui._mg_sprint_batch.call_args.args[1]] == [west.TURN, west.REAR]
        escort.drive_dulu.assert_called_once()
        assert escort.drive_dulu.call_args.args[1:] == (west.HERD[0], west.PEN)


@pytest.fixture(autouse=True)
def _lock_is_a_lock(monkeypatch):
    """These cases model a real lock. herd_locked's enemy check is covered in test_dulu_markers."""
    from tasks.explore.minigames import dulu as herd, dulu_west

    monkeypatch.setattr(herd, 'herd_locked', lambda ui: ui.is_field_locked_on())
    monkeypatch.setattr(dulu_west, 'herd_locked', lambda ui: ui.is_field_locked_on())
