"""Verify the manual-action guard at the frame rates observed on the two open cages and waterfall."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.combat.field import FieldCombat
from tasks.explore.minigames import cage_pursuit, camps, escort
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import FAILED

NEAR = [EnemyBar(605, 268, 70, 5)]
FAR = [EnemyBar(605, 190, 70, 2)]


def _session(monkeypatch, pid):
    ui = WorldMinigames.__new__(WorldMinigames)
    spec = minigame_spec(pid)
    cage = spec.object_world_pos(spec.objects_by_tag('cage')[0])
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), screenshot_interval_set=Mock())
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.is_in_main = lambda: True
    ui.appear = ui.is_flying = ui.is_mounted = ui.is_auto_fighting = ui.is_field_combat = lambda *a: False
    ui.is_combo = lambda: True
    ui.control_release = Mock()
    ui.joystick_hold = Mock(side_effect=AssertionError('unexpected joystick input'))
    ui.minimap = SimpleNamespace(observer=Mock())
    ui.stamp, ui.pos, ui.bars = 0., cage[:2], NEAR
    ui.field_fight = Mock()
    ui._mg_camp_pursuit = None
    ui._mg_move_to = Mock()
    ui.interact_until_gone = Mock()
    ui.rescue = True
    ui.camera = 3.

    def update(image, rotation=False):
        fix = SimpleNamespace(local=True, position=ui.pos, plane=spec.plane, similarity=.95, inlier=.75,
                              camera=ui.camera)
        if ui.pos is not None:
            ui.minimap.observer(image, fix)
        return fix

    ui.minimap.update = Mock(side_effect=update)
    monkeypatch.setattr(escort, 'time', SimpleNamespace(monotonic=lambda: ui.stamp))
    monkeypatch.setattr(escort, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(escort, 'get_button', lambda a: SimpleNamespace(match=lambda _: False))
    monkeypatch.setattr(escort, '_rescue_frame', lambda _: ui.rescue)
    monkeypatch.setattr(cage_pursuit, 'enemy_bars', lambda _: ui.bars)
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda _: ui.bars)
    monkeypatch.setattr(cage_pursuit, '_close_plate', lambda _: False)
    monkeypatch.setattr(camps, '_close_plate', lambda _: False)
    parent = Mock(return_value=False)
    monkeypatch.setattr(FieldCombat, 'field_far_walk', parent)
    return ui, spec, cage, parent


@pytest.mark.parametrize('pl', [20398, 20399, 20401])
@pytest.mark.parametrize('seen', ['combo', 'bar', 'quiet', 'old'])
def test_guard_contact_after_the_trigger_can_only_suppress_provocation(monkeypatch, pl, seen):
    ui, spec, cage, _ = _session(monkeypatch, pl)
    ui.is_combo = lambda: seen == 'combo'
    ui.bars = NEAR if seen == 'bar' else []
    ui.field_fight.return_value = 'win'
    old = ui.minimap.observer
    assert escort._cage_encounter(ui, spec, cage, engaged=seen == 'old') is None
    ui.field_fight.assert_called_once_with(provoke=seen == 'quiet', timeout=140, shiny_action='abort')
    assert ui.minimap.observer is old and ui._mg_camp_pursuit is None


def test_20398_manual_refresh_catches_the_entire_1420ms_departure(monkeypatch):
    ui, spec, cage, parent = _session(monkeypatch, 20398)
    old = ui.minimap.observer
    retry = Mock(return_value=False)
    monkeypatch.setattr(escort, '_guard_check', retry)

    def fight(**kw):
        assert not kw['provoke']
        for i, (stamp, point, bars) in enumerate([
            (0., (1098.8, 1376.79), []), (.73, (1097.39, 1377.55), []), (1.42, (1096.37, 1380.08), NEAR),
        ], start=1):
            ui.stamp, ui.pos, ui.bars = stamp, point, bars
            ui.device.image[120, 240] = i
            ui.field_far_walk(bars)
        pytest.fail('must stop at 9.16 m before the next 12.08 m fix')

    ui.field_fight.side_effect = fight
    assert escort._cage_encounter(ui, spec, cage, False) == FAILED
    assert ui.minimap.update.call_count == old.call_count == 3
    assert ui.minimap.observer is old and ui._mg_camp_pursuit is None
    assert parent.call_count == 2
    retry.assert_called_once()
    ui.control_release.assert_called_once()
    ui.device.screenshot_interval_set.assert_called_once_with()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('pl,point,yaw,bars', [
    (20399, (898.04, 1079.84), 270., []),
    (20399, (900.5, 1081.5), 270., FAR),
    (20398, (1096.37, 1380.08), 325., FAR),
    (20401, (-120.89, 151.10), 0., []),
    (20401, (-121.78, 157.36), 0., FAR),
])
def test_guard_holds_no_more_than_the_existing_encounter_budget(monkeypatch, pl, point, yaw, bars):
    ui, spec, cage, parent = _session(monkeypatch, pl)
    ui.pos, ui.camera, ui.bars = point, yaw + 3., bars

    def fight(**kw):
        for ui.stamp in (0., .6, 1.8):
            assert ui.field_far_walk(bars)
        ui.stamp = 2.5
        ui.field_far_walk(NEAR)
        pytest.fail('must not release the pause after the wait limit')

    ui.field_fight.side_effect = fight
    assert escort._cage_encounter(ui, spec, cage, True) == FAILED
    assert ui.control_release.call_count == 4 and ui._mg_camp_pursuit is None
    parent.assert_not_called()
    ui.joystick_hold.assert_not_called()


@pytest.mark.parametrize('bad', [
    'near', 'inward', 'stale', 'hud', 'boss', 'layered', 'plate', 'special', 'close', 'popup', 'flight', 'time',
])
def test_20399_only_fresh_safe_actions_continue_and_restore_the_old_guard(monkeypatch, bad):
    ui, spec, cage, parent = _session(monkeypatch, 20399)
    old = ui._mg_camp_pursuit = object()

    def fight(**kw):
        ui.pos, ui.bars = (898.04, 1079.84), []
        assert ui.field_far_walk([])
        ui.stamp, ui.camera = (.7 if bad != 'time' else 140.), 93.
        if bad == 'stale':
            ui.pos = None
        if bad == 'hud':
            ui.rescue = False
        if bad == 'boss':
            monkeypatch.setattr(cage_pursuit, 'boss_hp_ratio', lambda _: .7)
        if bad == 'layered':
            monkeypatch.setattr(cage_pursuit, 'boss_active_layer_ratio', lambda _: .7)
        if bad == 'plate':
            ui.field_kibo_plates = lambda: [object()]
        if bad == 'special':
            ui.field_special_kibo = lambda: 'special'
        if bad == 'close':
            monkeypatch.setattr(cage_pursuit, '_close_plate', lambda _: True)
        if bad == 'popup':
            ui.appear = lambda a: True
        if bad == 'flight':
            ui.is_flying = lambda: True
        ui.field_far_walk(FAR if bad == 'inward' else NEAR)
        return 'win'

    ui.field_fight.side_effect = fight
    ok = bad in ('near', 'inward')
    assert escort._cage_encounter(ui, spec, cage, True) == (None if ok else FAILED)
    assert parent.call_count == int(ok)
    assert ui._mg_camp_pursuit is old
    ui.joystick_hold.assert_not_called()
