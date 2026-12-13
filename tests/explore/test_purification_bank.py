"""PL20127: the last dry westward leg approached another group, then the shore."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.combat.field import FieldCombat
from tasks.explore.minigames import camps
from tasks.explore.minigames import purification_bank as bank
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED, SKIP

START = (-167.39, 440.66)
FAR = [EnemyBar(605, 202, 70, 2)]


@pytest.fixture
def field(monkeypatch):
    ui = WorldMinigames.__new__(WorldMinigames)
    spec = minigame_spec(20127)
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), screenshot_interval_set=Mock())
    ui.nav_walk = lambda pid=spec.plane: load_walk(pid)
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.minimap = SimpleNamespace(position=START)
    ui.camera = 255.
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=spec.plane, camera=ui.camera, similarity=.97, inlier=.8)
    ui.is_in_main = lambda: True
    ui.is_field_combat = ui.is_auto_fighting = ui.is_mounted = ui.is_flying = ui.is_combo = lambda: False
    ui.appear = lambda a, **kw: a == bank.MG_SUBMAP_CHALLENGE_CHECK
    ui.field_special_kibo = ui._mg_dismount = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.camera_set = Mock(return_value=True)
    ui.control_release = Mock()
    ui.interact_until_gone = ui._mg_move_to = Mock(side_effect=AssertionError('no movement or reward here'))
    ui.chest_count = 0
    monkeypatch.setattr(bank, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(bank, 'time', SimpleNamespace(monotonic=lambda: 1.))
    monkeypatch.setattr(bank.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: '0')
    monkeypatch.setattr(bank.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: '3')
    return ui, spec


@pytest.mark.parametrize('point,heading,held', [
    (START, 252., True), ((-171.42, 440.68), 229., True),
    (START, 50., False), ((-155.61, 443.18), 80., False),
])
def test_20127_dry_ground_cannot_authorise_walking_into_group_5236(field, point, heading, held):
    ui, spec = field
    core = spec.object_world_pos(spec.objects_by_tag('core')[0])
    assert camps._dry_wave_step(ui.nav_walk(), point, heading, core)
    ui.camera = heading + 3.
    ui.minimap.position = point
    assert bank._BankGuard(spec).hold(ui, FAR) is held
    assert ui.control_release.call_count == int(held)


@pytest.mark.parametrize('p,bars', [
    ((-173.04, 436.5), []), ((-147.39, 422.33), [EnemyBar(605, 219, 70, 5)]),
    ((-149.0, 420.73), []), ((-149.93, 420.7), FAR),
])
def test_20127_no_attacks_at_the_neighbour_or_shore_even_without_a_distant_bar(field, p, bars):
    ui, spec = field
    ui.minimap.position = p
    with pytest.raises(bank.PursuitStopped):
        bank._BankGuard(spec).hold(ui, bars)
    ui.control_release.assert_called_once()


@pytest.mark.parametrize('bad', [
    None, 'stale', 'gate', 'lost', 'plate', 'special', 'close', 'combo', 'bar', 'wave', 'three', 'first_only',
    'frozen', 'drift', 'other_bank', 'turn', 'later', 'late', 'popup', 'unknown',
])
def test_20127_one_camera_recheck_only_if_the_first_guard_can_still_be_seen(field, monkeypatch, bad):
    ui, spec = field
    parent = Mock(side_effect=AssertionError('must release before the ordinary walk'))
    monkeypatch.setattr(FieldCombat, 'field_far_walk', parent)
    old = ui._mg_camp_pursuit = object()
    if bad == 'other_bank':
        ui.minimap.position = (-171.42, 440.68)
        ui.camera = 232.

    def fight(**kw):
        assert kw['provoke'] is False and kw['shiny_action'] == 'abort'
        for i in range(4):
            if i == 2 and bad == 'lost':
                ui.minimap.position = None
            assert ui.field_far_walk(FAR)
        pytest.fail('must stop this encounter')

    def frames(**kw):
        for i in range(1 if bad == 'first_only' else 2):
            ui.device.image[120:240, 240:420] = 15 if bad == 'frozen' else i * 75
            if bad == 'gate':
                ui.nav_flight_clear_of_gates = lambda *a: False
            if bad == 'plate':
                ui.field_kibo_plates = lambda: [object()]
            if bad == 'special':
                ui.field_special_kibo = lambda: 'special'
            if bad == 'close':
                monkeypatch.setattr(bank, '_close_plate', lambda _: True)
            if bad == 'combo':
                ui.is_combo = lambda: True
            if bad == 'bar':
                monkeypatch.setattr(bank, 'enemy_bars', lambda _: FAR)
            if bad == 'wave':
                monkeypatch.setattr(bank.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: '1')
            if bad == 'three':
                monkeypatch.setattr(bank.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: '4')
            if bad == 'stale':
                ui.camera = None
            if bad == 'drift':
                ui.minimap.position = (-164.75, 440.6)
            if bad == 'popup':
                ui.appear = lambda *a, **kw: True
            if bad == 'unknown':
                ui.appear = lambda *a, **kw: False
            if bad == 'turn':
                ui.camera_set.return_value = False
            yield None

    ui.loop = frames
    ui.field_fight = Mock(side_effect=fight)
    result = bank.fight_on_bank(ui, spec, 2. if bad == 'late' else 100., review=bad != 'later')
    assert result == {None: 'none', 'plate': 'avoid', 'close': 'avoid', 'special': 'avoid'}.get(bad, FAILED)
    assert ui._mg_camp_pursuit is old
    assert ui.camera_set.call_count == int(bad in (None, 'turn'))
    assert 1 <= ui.control_release.call_count <= 4
    ui.field_fight.assert_called_once()
    ui.device.screenshot_interval_set.assert_called_once()
    parent.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_20127_scope_is_limited_to_the_first_verified_interruption(field, monkeypatch):
    ui, spec = field
    guard = camps._guards(spec)[0]
    assert 11. < math.dist(guard[:2], START) < 12.
    assert bank._return_path(ui, spec, ui.nav_walk(), START, guard)
    monkeypatch.setattr(camps, '_observe', Mock(side_effect=[('combat', 0), (SKIP, None)]))
    ui._mg_settle = Mock()
    ui._mg_camp_pursuit = None

    def fight(**kw):
        assert ui._mg_purification is spec
        assert isinstance(ui._mg_camp_pursuit, bank._BankGuard)
        for _ in range(4):
            assert ui.field_far_walk(FAR)
        pytest.fail('unbounded pursuit')

    def frames(**kw):
        for i in range(2):
            ui.device.image[120:240, 240:420] = i * 75
            yield None

    ui.field_fight = Mock(side_effect=fight)
    ui.loop = frames
    assert camps.clear_camp(ui, spec) == SKIP
    assert ui._mg_purification is None and ui._mg_camp_pursuit is None
    ui.field_fight.assert_called_once()
    ui.camera_set.assert_called_once()
    ui.interact_until_gone.assert_not_called()
