"""Reproduce the observed T03 wave and terrain transitions without private screenshots."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


def _playback(monkeypatch, pl, states):
    ui = Mock()
    spec = minigame_spec(pl)
    ui.device.image = None
    ui.chest_count = 0
    ui.is_in_main.return_value = True
    ui.appear.return_value = False
    ui.is_field_combat.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.minimap.position = spec.pos[:2]
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, similarity=.98, inlier=.82, camera=320.)
    ui.interact_until_gone.return_value = True
    ui.field_fight.return_value = 'win'
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = spec.pos[2]

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.minimap.position = target[:2]
        return True

    ui._mg_move_to.side_effect = move
    monkeypatch.setattr(camps, '_observe', Mock(side_effect=states))
    return ui, spec


@pytest.mark.parametrize('pl, index, expected', [(10096, 0, 109.34), (10047, 1, 155.44)])
def test_spawn_height_is_not_a_landing_layer(monkeypatch, pl, index, expected):
    ui, spec = _playback(monkeypatch, pl, [])
    spawn = camps._guards(spec)[index]
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    assert spawn[2] - reward[2] > 4.
    point = camps._wave_approach(ui, spec, spawn, reward, spec.pos[:2])
    assert point[:2] == spawn[:2] and point[2] == pytest.approx(expected, abs=.05)
    for unknown in (None, 130.):
        ui.nav_height_here.return_value = unknown
        assert camps._wave_approach(ui, spec, spawn, reward, spec.pos[:2]) is None


def test_10096_after_two_waves_returns_to_the_third_group_on_foot(monkeypatch):
    ui, spec = _playback(monkeypatch, 10096, [
        ('quiet', 2), ('quiet', 2), ('combat', 2), ('quiet', None), ('quiet', None),
    ])
    ui.minimap.position = (-82.78, 691.44)
    assert camps.clear_camp(ui, spec) == DONE
    first = ui._mg_move_to.call_args_list[0]
    assert first.args[1] == camps._guards(spec)[2]
    assert first.kwargs['speed'] == 'run' and first.kwargs['timeout'] == 18.
    ui.camera_set.assert_called_once_with(80., threshold=20, trials=2)
    ui.field_fight.assert_called_once()
    assert not ui.field_fight.call_args.kwargs['provoke']
    assert ui.chest_count == 1


def test_20129_rechecks_real_core_before_an_unconfirmed_wave(monkeypatch):
    ui, spec = _playback(monkeypatch, 20129, [('quiet', None)] * 4)
    ui.interact_until_gone.return_value = False
    assert camps.clear_camp(ui, spec) == FAILED
    core = spec.object_world_pos(spec.objects_by_tag('core')[0])
    assert ui._mg_move_to.call_args_list[0].args[1] == core
    assert all(c.args[1] not in camps._guards(spec) for c in ui._mg_move_to.call_args_list)
    ui.field_fight.assert_not_called()
    assert ui.chest_count == 0


def test_late_wave_can_resume_after_multiple_short_earlier_encounters(monkeypatch):
    ui, spec = _playback(monkeypatch, 20128, [
        ('combat', 0), ('combat', 0), ('combat', 1), ('combat', 1), ('combat', 2), ('quiet', None),
    ])
    ui.field_fight.side_effect = ('win', 'win', 'timeout', 'win', 'win')
    assert camps.clear_camp(ui, spec) == DONE
    assert ui.field_fight.call_count == 5
    assert all(not c.kwargs['provoke'] and c.kwargs['shiny_action'] == 'abort'
               for c in ui.field_fight.call_args_list)


@pytest.mark.parametrize('counts', [(1, 1, 1), (2, 1), (3,), (None,)])
def test_repeat_regression_and_lost_objective_do_not_authorise_combat(monkeypatch, counts):
    ui, spec = _playback(monkeypatch, 20127, [('combat', n) for n in counts])
    assert camps.clear_camp(ui, spec) == FAILED
    assert ui.field_fight.call_count == len(counts) - 1
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('source', ['plate', 'rare', 'large', 'popup'])
def test_t03_protection_rechecked_before_acting_on_observation(monkeypatch, source):
    ui, spec = _playback(monkeypatch, 20120, [('combat', 1)])
    if source == 'plate':
        ui.field_kibo_plates.return_value = [object()]
    elif source == 'rare':
        ui.field_special_kibo.return_value = ('shiny',)
    elif source == 'large':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    else:
        ui.appear.return_value = True
    assert camps.clear_camp(ui, spec) in (SKIP, FAILED)
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()
