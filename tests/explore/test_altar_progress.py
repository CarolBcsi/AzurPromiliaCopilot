"""Verify T14 repair identities independently of the order of the HUD rows."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tasks.explore.minigames import altar
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.explore.minigames.solvers_extra import child_playable_spec, parse_t14_child_ids
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_altar import _row, _ui


def test_altar_goal_labels_agree_with_the_child_spawners_on_every_board():
    label_for_spawner = {
        99010: '击败守卫怪物修复石柱',
        6021523: '完成祭火之坛修复石柱',
        6021530: '完成列序石柱修复石柱',
        6040900: '完成列序石柱修复石柱',
        6040720: '完成巡灵踏板修复石柱',
        6021490: '完成遗碑方阵修复石柱',
    }
    for spec in minigame_specs(types=[14]):
        goals = altar.repair_goals(spec)
        for cid, goal in zip(parse_t14_child_ids(spec), goals, strict=True):
            child = child_playable_spec(spec, cid)
            labels = {label_for_spawner[o.spawner] for o in child.objects if o.spawner in label_for_spawner}
            assert labels == ({goal} if len(child.objects) > 1 else set())
            if len(child.objects) == 1:
                assert goal == '修复石柱'


def test_three_independent_counters_are_order_insensitive_and_can_split():
    goals = altar.repair_goals(minigame_spec(10200))
    rows = [_row('修复石柱 0/1'), _row('击败守卫怪物修复石柱（1／1）'),
            _row('完成祭火之坛修复石柱', (123, 261)), _row('1/1', (245, 265))]
    assert altar.repair_progress(rows, goals) == (2, {0, 1})
    assert altar.repair_progress(rows[:-1] + [_row('1/1', (245, 283))], goals) is None
    assert altar.repair_progress(rows + [_row('修复石柱 1/3')], goals) is None
    assert altar.repair_progress(rows + [_row('完成祭火之坛修复石柱 0/1')], goals) is None
    assert altar.repair_progress(rows, altar.repair_goals(minigame_spec(10199))) is None


def test_jp_aggregate_and_individual_labels_survive_the_region_upgrade():
    goals = altar.repair_goals(minigame_spec(10199))
    rows = [_row('石柱を修復する 0/1'), _row('守衛モンスターを倒して石柱を修復する 1/1'),
            _row('巡霊プレートの仕掛けを解いて石柱を修復する 1/1')]
    assert altar.repair_progress(rows, goals) == (2, {0, 1})
    assert altar.repair_progress([_row('石柱を修復する 2/3')], goals) == (2, set())
    assert altar.repaired([_row('石柱を修復する 13/3')]) is None


@pytest.mark.parametrize('pl,here', [(10200, (-531.03, -26.72)), (10199, (214.2, -322.7))])
def test_parent_sign_accepts_only_the_stable_single_action(monkeypatch, pl, here):
    spec = minigame_spec(pl)
    ui = _ui(spec)
    origin = spec.object_world_pos(spec.objects_by_tag('main')[0])
    ui.appear = lambda *a, **k: False
    fix = SimpleNamespace(position=here, local=True, similarity=.98, inlier=.75)
    ui.minimap.update = lambda *a, **k: fix
    for rows in ([_row('开启宝箱')], [_row('开启', (803, 339))], [_row('开启'), _row('开启宝箱')]):
        monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: rows)
        assert not altar._press(ui, origin, altar.START_ALTAR)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [_row('开启')])
    fix.local = False
    assert not altar._press(ui, origin, altar.START_ALTAR)
    fix.local = True
    assert altar._press(ui, origin, altar.START_ALTAR)
    assert ui.clicks == ['开启']


@pytest.mark.parametrize('bad', [
    [_row('修复石柱', (110, 260)), _row('0/3', (225, 260)), _row('2/3', (303, 260))],
    [_row('修复石柱', (110, 260)), _row('0/3', (84, 260))],
    [_row('修复石柱', (110, 260)), _row('0/3', (225, 300))],
    [_row('击败守卫怪物修复石柱 1/3')],
    [_row('修复石柱 3/3'), _row('修复石柱 0/1')],
    [_row('修复石柱 0/3'), _row('修复石柱 2/1')],
])
def test_inconsistent_rows_do_not_confirm_a_repair(bad):
    assert altar.repair_progress(bad, altar.repair_goals(minigame_spec(10200))) is None


def test_combined_rotary_count_does_not_identify_which_pillar_was_repaired(monkeypatch):
    spec = minigame_spec(10194)
    ui = _ui(spec)
    rows = [_row('完成列序石柱修复石柱1/2'), _row('击败守卫怪物修复石柱1/1')]
    assert altar.repair_progress(rows, altar.repair_goals(spec)) == (2, {0})
    monkeypatch.setattr(altar.OCR_ALTAR_GOALS, 'detect_and_ocr', lambda _: rows)
    assert ui.solve_t14_altar(spec) == FAILED
    assert not ui.clicks
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_resume_runs_only_the_confirmed_unfinished_child(monkeypatch):
    spec = minigame_spec(10200)
    ui = _ui(spec)
    ui.solve_t09_spirit_steps = MagicMock(return_value=DONE)

    def objectives(_):
        return [_row('击败守卫怪物修复石柱1/1'), _row('修复石柱1/1'),
                _row(f'完成祭火之坛修复石柱{int(bool(ui.clicks))}/1')]

    monkeypatch.setattr(altar.OCR_ALTAR_GOALS, 'detect_and_ocr', objectives)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [_row('修复')])
    assert ui.solve_t14_altar(spec) == DONE
    assert ui.clicks == ['修复']
    assert ui.solve_t09_spirit_steps.call_args.args[0].id == 10174
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)


def test_progress_with_alternating_child_identities_never_arms_a_resume(monkeypatch):
    spec = minigame_spec(10200)
    ui = _ui(spec)
    rows = iter([[_row(f'击败守卫怪物修复石柱{n}/1'), _row(f'修复石柱{1 - n}/1'),
                  _row('完成祭火之坛修复石柱0/1')] for n in (1, 0, 1, 0)])
    monkeypatch.setattr(altar.OCR_ALTAR_GOALS, 'detect_and_ocr', lambda _: next(rows))
    assert ui.solve_t14_altar(spec) == FAILED
    assert not ui.clicks and len(ui.moves) == 1
    ui._mg_claim_all_rewards.assert_not_called()


def test_pillar_turn_still_requires_two_matching_rows(monkeypatch):
    spec = minigame_spec(10200)
    ui = _ui(spec)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=ui.minimap.position, local=True,
                                                        similarity=.96, inlier=.8)
    pos = (spec.pos[0], spec.pos[1] + 1.9, spec.pos[2])
    ui.camera_set = MagicMock()
    ui._mg_face_nearby = MagicMock()
    rows = iter([[], [], [], [], [_row('修复')], [], [_row('修复')], [_row('修复')]])
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: next(rows))
    assert altar._interact_at_pillar(ui, spec, pos, altar.REPAIR)
    ui.camera_set.assert_called_once()
    ui._mg_face_nearby.assert_called_once_with(pos)
    assert ui.clicks == ['修复']
