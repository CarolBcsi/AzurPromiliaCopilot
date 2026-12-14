"""Replay the two PL11024 contacts before the displacement towards group 5140."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.combat.enemy import EnemyBar
from tasks.combat.field import FieldCombat
from tasks.explore.minigames import stronghold_bank as bank, stronghold_edge
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED
from tests.explore.test_stronghold_bank import _session

START = (390.31, -131.19)
WEST = (385., -128.8)
FIRST = [EnemyBar(410, 35, 145, 3), EnemyBar(523, 209, 70, 2)]
THIN = EnemyBar(448, 86, 121, 3)
CLOSE = EnemyBar(503, 167, 114, 5)


@pytest.fixture
def island(monkeypatch):
    ui, spec, fix = _session(monkeypatch, 11024)
    fix.position, fix.camera = START, 321.1
    ui._mg_camp_pursuit = None
    ui.appear.side_effect = lambda button: button == bank.MG_STRONGHOLD_TREASURE
    ui.now = .5
    monkeypatch.setattr(bank, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(stronghold_edge, 'game_lang', lambda: 'cn')
    yield ui, spec, fix
    bank.walk_pulse.assert_not_called()
    ui.joystick_hold.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _new_view(ui, dt=.5):
    ui.now += dt
    ui.device.image[120:240, 240:420] ^= 160


def test_spotted_birds_can_use_the_field_controller_but_never_the_far_walk(island):
    ui, spec, fix = island

    def run(**kwargs):
        guard = ui._mg_camp_pursuit
        assert isinstance(guard, bank._IslandGuard)
        assert kwargs == {'timeout': 7., 'provoke': False, 'shiny_action': 'abort'}
        # 19:54:42.715, the active view has one upper and one lower bar.
        _new_view(ui)
        fix.position = (390.31, -131.18)
        assert not guard.hold(ui, FIRST)
        assert not FieldCombat.field_far_walk(ui, FIRST)
        _new_view(ui)
        assert not guard.hold(ui, [CLOSE])
        assert not FieldCombat.field_far_walk(ui, [CLOSE])
        _new_view(ui)
        assert guard.hold(ui, [THIN])
        _new_view(ui)
        ui.is_combo.return_value = True
        assert guard.hold(ui, [])
        assert ui.control_release.call_count == 2
        _new_view(ui)
        assert guard.hold(ui, [CLOSE])
        _new_view(ui)
        assert not guard.hold(ui, [CLOSE])
        return 'timeout'

    ui.field_fight.side_effect = run
    assert stronghold_edge.guard_bout(ui, spec, timeout=24.) == 'timeout'
    assert ui._mg_camp_pursuit is None


@pytest.mark.parametrize('bad', [
    'frozen', 'stale', 'cutin', 'no_bars', 'edge_bar', 'overhead', 'far', 'multiple_far',
    'unknown', 'drift', 'objective', 'slow',
])
def test_missing_or_unstable_guard_holds_control_without_turning_it_into_an_attack(island, bad):
    ui, _, fix = island
    guard = bank._IslandGuard(load_walk(100000))
    guard.previous = guard.observe(ui)
    if bad == 'frozen':
        ui.now += .5
    else:
        _new_view(ui, 3. if bad == 'stale' else .5)
    bars = {
        'no_bars': [], 'edge_bar': [EnemyBar(1160, 90, 120, 4)], 'overhead': [EnemyBar(404, 69, 138, 3)],
        'far': [THIN], 'multiple_far': [THIN, EnemyBar(523, 209, 70, 2)], 'unknown': [object()],
    }.get(bad, [CLOSE])
    if bad == 'cutin':
        ui.is_in_main.return_value = False
    if bad == 'drift':
        fix.position = (391., -131.)
    if bad == 'objective':
        ui.appear.side_effect = lambda b: False
    if bad == 'slow':
        def delayed(*args, **kwargs):
            ui.now += .51
            return fix

        ui.minimap.update.side_effect = delayed
    assert guard.hold(ui, bars)
    ui.control_release.assert_called_once()


@pytest.mark.parametrize('p', [
    (389.57, -129.07), (387.64, -127.56), (382.82, -126.92), (381.29, -126.31),
    (379.11, -122.02), (379.91, -117.49), (379.1, -112.42),
])
def test_first_walk_west_and_followup_departures_are_outside_the_verified_bank(island, p):
    ui, spec, fix = island
    assert math.dist(START, WEST) > 5.
    assert bank._bank_path(load_walk(100000), 11024, START)
    assert not bank._bank_path(load_walk(100000), 11024, p)
    fix.position = p
    assert bank.island_bout(ui, spec, 24.) == FAILED
    ui.field_fight.assert_not_called()
    assert ui._mg_camp_pursuit is None


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'missing', 'context', 'height', 'gate', 'stale', 'plane', 'popup', 'flight', 'boss',
    'old_hook', 'expired', 'narrow', 'wild', 'rare', 'close', 'displaced', 'error',
])
def test_island_protections_and_hook_lifetime(island, monkeypatch, bad):
    ui, spec, fix = island
    if bad == 'jp':
        monkeypatch.setattr(bank, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = bank.minigame_spec(11025)
    if bad == 'missing':
        ui.nav_walk.side_effect = lambda _: None
    if bad == 'context':
        ui._has_nav_context.return_value = False
    if bad == 'height':
        ui.nav_height_here.return_value = 140.2
    if bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'stale':
        fix.local = False
    if bad == 'plane':
        fix.plane = 101000
    if bad == 'popup':
        ui.appear.side_effect = lambda button: True
    if bad == 'flight':
        ui.is_flying.return_value = True
    if bad == 'boss':
        monkeypatch.setattr(bank, 'boss_hp_ratio', lambda image: .9)
    if bad == 'old_hook':
        ui._mg_camp_pursuit = Mock()
    previous = ui._mg_camp_pursuit

    def encounter(**kwargs):
        if bad == 'error':
            raise RuntimeError('interrupted')
        if bad == 'narrow':
            assert kwargs['timeout'] == 2.
            return 'none'
        if bad == 'wild':
            ui.field_kibo_plates.return_value = [object()]
        if bad == 'rare':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'close':
            monkeypatch.setattr(bank, '_close_plate', lambda _: True)
        if bad == 'displaced':
            fix.position = (387.64, -127.56)
        _new_view(ui)
        ui._mg_camp_pursuit.hold(ui, [CLOSE])
        pytest.fail('A protection should interrupt the field controller')

    ui.field_fight.side_effect = encounter
    timeout = {'expired': 0., 'narrow': 2.}.get(bad, 24.)
    if bad == 'error':
        with pytest.raises(RuntimeError):
            bank.island_bout(ui, spec, timeout)
    else:
        expected = 'avoid' if bad in ('wild', 'rare', 'close') else 'none' if bad == 'narrow' else FAILED
        assert bank.island_bout(ui, spec, timeout) == expected
    if bad in ('wild', 'rare', 'close', 'displaced'):
        ui.control_release.assert_called_once()
        ui.device.screenshot_interval_set.assert_called_once_with()
    elif bad not in ('narrow', 'error'):
        ui.field_fight.assert_not_called()
    assert ui._mg_camp_pursuit is previous
