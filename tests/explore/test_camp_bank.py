"""Replay the PL20286 river bank, including the 02:05 walk in the wrong direction."""
import math
import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camp_catch
from tasks.chest.indicator import ChestIndicator
from tasks.explore.minigames import camp_bank as bank
from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.keywords import WorldInteraction_23
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.fixture(autouse=True)
def guards_out_of_view(monkeypatch):
    """PL20286's bats are catchable (camp_roster.KIBO_CHASER). The catch path found no guard tag in view or left the
    chaser's fight to the bounded fight, so the ordinary approach goes on (catch_camp_guards returns None)."""
    monkeypatch.setattr(camp_catch, 'catch_camp_guards', lambda *args: None)
    from tasks.explore.minigames import camp_defeat

    monkeypatch.setattr(camp_defeat, 'defeat_camp_guards', lambda *args: None)


@pytest.fixture
def scene(monkeypatch):
    ui = WorldMinigames.__new__(WorldMinigames)
    spec = minigame_spec(20286)
    ui.nav_walk = lambda pid=spec.plane: load_walk(pid)
    ui.nav_gates_closed = lambda *a: []
    ui.nav_fly_has_stamina = False
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.minimap = SimpleNamespace(position=bank.BANK, plane=spec.plane)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, plane=ui.minimap.plane, local=True, camera=ui.camera, similarity=.95, inlier=.73)
    ui.camera = 90.
    ui.is_in_main = lambda: True
    ui.is_mounted = ui.is_flying = ui.appear = ui._mg_is_challenge_hud = lambda *a, **k: False
    ui.is_field_combat = ui.is_combo = ui.is_auto_fighting = lambda: False
    ui.field_special_kibo = ui._mg_dismount = lambda: None
    ui.field_kibo_plates = lambda: []
    ui._mg_settle = Mock()
    ui._mg_move_to = Mock(side_effect=AssertionError('no automatic route retries on this bank'))
    ui.field_fight = Mock(side_effect=AssertionError('quiet visits must not engage'))
    ui.interact_until_gone = Mock(return_value=True)
    ui.row = SimpleNamespace(ocr_text='开启宝箱', matched_keyword=WorldInteraction_23, center=(809, 364))
    ui.interact_rows = lambda _: [ui.row] if ui.camera_set.call_count >= 2 else []
    ui.chest_count = 0
    ui.markers = [ChestIndicator((690, 450), 1)]
    monkeypatch.setattr(bank, 'chest_indicators', lambda _: ui.markers)
    monkeypatch.setattr(bank, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')

    def frames(**kw):
        for i in range(2):
            ui.device.image[120:280, 240:420] = i * 75
            yield None

    def walk(device, heading, duration):
        assert 150 <= duration <= 1050
        x, z = ui.minimap.position
        angle = math.radians(heading + ui.camera + bank.GotoController.CONE_OFFSET)
        stride = 1.3 * duration / 1000.
        ui.minimap.position = (x + stride * math.sin(angle), z + stride * math.cos(angle))

    ui.loop = frames
    ui.camera_set = Mock(side_effect=lambda yaw, **kw: setattr(ui, 'camera', yaw))
    monkeypatch.setattr(bank, 'walk_pulse', Mock(side_effect=walk))
    return ui, spec


def _visit(ui, spec, **kw):
    return bank.quiet_bank_visit(ui, spec, ui.minimap.position, spec.pos, time.monotonic() + 60., **kw)


@pytest.mark.parametrize('bad', [
    'other', 'staged', 'jp', 'glider', 'gate', 'path', 'roof', 'pad', 'hazard', None,
])
def test_20286_only_adjust_the_original_target_on_a_verified_bank(scene, monkeypatch, bad):
    ui, spec = scene
    target = spec.to_route_target()
    if bad == 'other':
        target = minigame_spec(20290).to_route_target()
    if bad == 'staged':
        target = replace(target, position=(741., 4.))
    if bad == 'jp':
        monkeypatch.setattr(bank, 'game_lang', lambda: 'jp')
    if bad == 'glider':
        ui.nav_fly_has_stamina = True
    if bad == 'gate':
        ui.nav_gate_at = lambda _, p: p == target.position
    if bad == 'path':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **kw: True
    if bad == 'pad':
        monkeypatch.setattr(bank, '_clear_pad', lambda *a: False)
    if bad == 'hazard':
        monkeypatch.setattr(bank, 'select_targets', lambda *a, **kw: [SimpleNamespace(position=(740., 3.))])
    adjusted = bank.bank_route_target(ui, target)
    assert adjusted.key == target.key
    if bad:
        assert adjusted is target
    else:
        assert adjusted.position == bank.BANK
        assert adjusted.height == pytest.approx(241.16, abs=.02)
        assert not bank._clear_pad(ui.nav_walk(), (745.58, 3.53), 241.34)
        assert bank._clear_pad(ui.nav_walk(), bank.BANK, adjusted.height)
    bank.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    'reverse', 'stalled', 'overshoot', 'water', 'boss', 'layered', 'special', 'plate', 'close', 'combat',
    'mounted', 'flight', 'plane', 'layer', 'frozen', 'gate', 'popup', 'old_guard', 'territory',
])
def test_20286_quiet_signal_stops_at_the_first_unsafe_step(scene, monkeypatch, bad):
    ui, spec = scene
    if bad == 'old_guard':
        ui.minimap.position = (747.3, 1.9)
    if bad == 'territory':
        ui.minimap.position = (733.02, 8.09)
    if bad == 'water':
        ui.minimap.position = (757.39, -55.34)
    if bad in ('reverse', 'stalled', 'overshoot'):
        x = {'reverse': 741.7, 'stalled': 741., 'overshoot': 737.8}[bad]
        bank.walk_pulse.side_effect = lambda *a: setattr(ui.minimap, 'position', (x, 2.5))
    if bad == 'boss':
        monkeypatch.setattr(bank, 'boss_hp_ratio', lambda _: .9)
    if bad == 'layered':
        monkeypatch.setattr(bank, 'boss_active_layer_ratio', lambda _: .4)
    if bad == 'special':
        ui.field_special_kibo = lambda: 'special'
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    if bad == 'close':
        monkeypatch.setattr(bank, '_close_plate', lambda _: True)
    if bad == 'combat':
        ui.is_combo = lambda: True
    if bad == 'mounted':
        ui.is_mounted = lambda: True
    if bad == 'flight':
        ui.is_flying = lambda: True
    if bad == 'plane':
        ui.minimap.plane = 100000
    if bad == 'layer':
        ui.nav_height_here = lambda _: 224.
    if bad == 'frozen':
        ui.loop = lambda **kw: range(5)
    if bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'popup':
        ui.appear = lambda a, **kw: a == bank.POPUP_CONFIRM
    expected = {'special': SKIP, 'plate': SKIP, 'close': SKIP, 'combat': 'combat'}.get(bad, FAILED)
    assert _visit(ui, spec) == expected
    assert bank.walk_pulse.call_count == int(bad in ('reverse', 'stalled', 'overshoot'))
    ui.interact_until_gone.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', ['distance', 'missing', 'side', 'two', 'wrong', 'duplicate', 'stays', None])
def test_20286_walk_and_recheck_the_lid_without_credit_for_approach(scene, bad):
    ui, spec = scene
    if bad == 'missing':
        ui.markers = []
    if bad == 'distance':
        ui.markers = [ChestIndicator((690, 450), 2)]
    if bad == 'side':
        ui.markers = [ChestIndicator((690, 450), 1, 'right')]
    if bad == 'two':
        ui.markers *= 2
    if bad == 'wrong':
        ui.row.ocr_text = '打开'
    if bad == 'duplicate':
        ui.interact_rows = lambda _: [ui.row, ui.row]
    if bad == 'stays':
        ui.interact_until_gone.return_value = False
    assert _visit(ui, spec) == (DONE if bad is None else FAILED)
    assert ui.chest_count == int(bad is None)
    assert ui.interact_until_gone.call_count == int(bad in ('stays', None))
    assert 2 <= bank.walk_pulse.call_count <= 10
    assert math.dist(ui.minimap.position, spec.pos[:2]) <= 1.5
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', ['old_edge', 'expired', 'boss_after_turn', 'bar_after_turn', 'late_plate', None])
def test_20286_clear_camp_never_replans_after_a_quiet_bank_observation(scene, monkeypatch, bad):
    ui, spec = scene
    observe = Mock(return_value=('quiet', None))
    monkeypatch.setattr(camps, '_observe', observe)
    if bad == 'old_edge':
        ui.minimap.position = (747.3, 1.9)
    if bad == 'expired':
        monkeypatch.setattr(bank, 'time', SimpleNamespace(monotonic=lambda: float('inf')))
    if bad == 'boss_after_turn':
        monkeypatch.setattr(bank, 'boss_hp_ratio', lambda _: .5 if ui.camera_set.called else None)
    if bad == 'bar_after_turn':
        monkeypatch.setattr(bank, 'enemy_bars', lambda _: [object()] if ui.camera_set.called else [])
    if bad == 'late_plate':
        ui.field_kibo_plates = lambda: [object()] if bank.walk_pulse.called else []
    expected = DONE if bad is None else SKIP if bad == 'late_plate' else FAILED
    assert camps.clear_camp(ui, spec) == expected
    assert observe.call_count == (2 if bad == 'bar_after_turn' else 1)
    assert ui.chest_count == int(bad is None)
    assert ui.interact_until_gone.call_count == int(bad is None)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()


def test_20286_already_at_chest_rechecks_without_walking_to_group(scene):
    ui, spec = scene
    ui.minimap.position = (745.58, 3.53)
    ui.interact_rows = lambda _: [ui.row]
    assert _visit(ui, spec) == DONE
    ui.interact_until_gone.assert_called_once_with(bank.CHEST_INTERACTIONS, wait=1., taps=1, settle=.6)
    bank.walk_pulse.assert_not_called()
    ui.camera_set.assert_not_called()
