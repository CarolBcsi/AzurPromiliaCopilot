"""Replays of T03 waves, T12 elite fights and the exact golden chest interaction."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import DONE, FAILED, SKIP


def _camp(pl, monkeypatch):
    spec = minigame_spec(pl)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=None)
    ui.loop = lambda **kw: range(4)
    ui._mg_dismount = Mock()
    ui._mg_settle = Mock()
    ui._mg_face_nearby = Mock()
    ui.camera_set = Mock()
    ui.is_in_main = lambda: True
    ui.is_auto_fighting = ui.is_combo = ui.is_field_combat = lambda: False
    ui.appear = lambda *a, **k: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.field_fight = Mock(return_value='win')
    ui.interact_until_gone = Mock(return_value=True)
    ui.minimap = SimpleNamespace(position=spec.pos[:2])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=ui.minimap.position, similarity=0.93, inlier=0.68)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _im: [])

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.minimap.position = target[:2]
        return True

    ui._mg_move_to = Mock(side_effect=move)
    return ui, spec


def test_spawn_order_and_group_count_match_all_camps():
    for spec in minigame_specs(types=[3, 12]):
        assert len(camps._guards(spec)) == (3 if spec.type == 3 else 1)
        assert len(spec.objects_by_spawner(50030)) == 1
    spec = minigame_spec(10044)
    assert len(spec.objects_by_spawner(99016)) == 6
    assert camps._guards(spec) == [spec.object_world_pos(spec.objects_by_tag(f'monster_{i}')[0])
                                   for i in (1, 2, 3)]


def test_wave_counter_needs_two_agreeing_reads(monkeypatch):
    ui, _ = _camp(10096, monkeypatch)
    ui.appear = lambda *a, **k: True
    current = iter(('1', '2', '2', '2'))
    total = iter(('3', '8', '3', '3'))
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: next(current))
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: next(total))
    assert camps._observe(ui, 3) == ('quiet', 2)
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: '')
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: '3')
    assert camps._observe(ui, 3) == (FAILED, None)


def test_t03_20126_single_win_or_timeout_is_not_the_end(monkeypatch):
    ui, spec = _camp(20126, monkeypatch)
    states = iter([('combat', 0), ('combat', 1), ('combat', 2), ('quiet', None)])
    monkeypatch.setattr(camps, '_observe', lambda *_a: next(states))
    ui.field_fight.side_effect = ('win', 'timeout', 'win')
    assert ui.solve_t03_enemy_camp(spec) == DONE
    assert ui.field_fight.call_count == 3
    for call in ui.field_fight.call_args_list:
        assert not call.kwargs['provoke'] and call.kwargs['shiny_action'] == 'abort'
    assert ui._mg_settle.call_count == 2
    ui.interact_until_gone.assert_called_once()
    assert ui.chest_count == 1


def test_t03_waits_for_next_tagged_wave_and_requires_reward(monkeypatch):
    ui, spec = _camp(10096, monkeypatch)
    states = iter([('combat', 1), ('quiet', 2), ('combat', 2), ('quiet', None), ('quiet', None)])
    monkeypatch.setattr(camps, '_observe', lambda *_a: next(states))
    ui.field_fight.side_effect = ('timeout', 'win')
    ui.interact_until_gone.return_value = False
    assert ui.solve_t03_enemy_camp(spec) == FAILED
    assert ui._mg_move_to.call_args_list[0].args[1] == spec.object_world_pos(spec.objects_by_tag('monster_3')[0])
    assert ui._mg_move_to.call_args_list[-1].args[1] == spec.object_world_pos(spec.objects_by_tag('chest')[0])
    assert ui.field_fight.call_count == 2 and ui.chest_count == 0


def test_t03_no_attacks_outside_own_objective_or_claim_during_waves(monkeypatch):
    ui, spec = _camp(10044, monkeypatch)
    ui.is_combo = lambda: True
    assert ui.solve_t03_enemy_camp(spec) == FAILED
    ui.field_fight.assert_not_called()
    monkeypatch.setattr(camps, '_observe', lambda *_a: ('quiet', 1))
    assert ui.solve_t03_enemy_camp(spec) == FAILED
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('pl', [10096, 10185])
@pytest.mark.parametrize('hazard', ['special', 'plate'])
def test_special_or_wild_kibo_aborts_before_any_attack(monkeypatch, pl, hazard):
    ui, spec = _camp(pl, monkeypatch)
    if hazard == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    else:
        ui.field_kibo_plates = lambda: [object()]
    ui.is_auto_fighting = lambda: True
    assert ui.solver_for_type(spec.type)(spec) == SKIP
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('result, expected', [
    ('retreat', FAILED), ('shiny', SKIP), ('avoid', SKIP), ('shiny_starlink', SKIP), ('timeout', FAILED),
])
def test_t12_never_loots_or_attacks_again_on_retreat_or_protection(monkeypatch, result, expected):
    ui, spec = _camp(20323, monkeypatch)
    ui.is_combo = lambda: True
    ui.field_fight.return_value = result
    assert ui.solve_t12_guarded_chest(spec) == expected
    assert ui.field_fight.call_count == (2 if result == 'timeout' else 1)
    ui.interact_until_gone.assert_not_called()


def test_t12_rechecks_kibo_between_fights(monkeypatch):
    ui, spec = _camp(20323, monkeypatch)
    ui.is_combo = lambda: True
    ui.field_special_kibo = lambda: ('special',) if ui.field_fight.called else None
    assert ui.solve_t12_guarded_chest(spec) == SKIP
    ui.field_fight.assert_called_once()
    ui.interact_until_gone.assert_not_called()


def test_t12_empty_camp_or_unavailable_position_cannot_claim_field_chests(monkeypatch):
    ui, spec = _camp(10195, monkeypatch)
    ui.interact_until_gone.return_value = False
    assert ui.solve_t12_guarded_chest(spec) == FAILED
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.reset_mock()
    ui.minimap.position = None
    assert ui.solve_t12_guarded_chest(spec) == FAILED
    ui.interact_until_gone.assert_not_called()


def test_t12_20323_new_hostile_evidence_required_to_extend_fight(monkeypatch):
    ui, spec = _camp(20323, monkeypatch)
    ui.is_combo = lambda: ui.field_fight.call_count < 2
    ui.field_fight.side_effect = ('timeout', 'win')
    assert ui.solve_t12_guarded_chest(spec) == DONE
    assert ui.field_fight.call_count == 2 and ui.chest_count == 1
