"""PL10202: a quiet 1m investigation at the pillar must never start a search spiral."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import altar
from tasks.explore.minigames import altar_guard as guard
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP
from tests.explore.test_minigame_altar import _row, _ui


def _session(monkeypatch, case):
    parent = minigame_spec(10202)
    child = child_playable_spec(parent, 10213)
    goals = altar.repair_goals(parent)
    ui = _ui(child)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.nav_walk = lambda plane: load_walk(plane)
    ui.nav_gate_at = lambda *a: case == 'gate'
    ui.nav_flight_clear_of_gates = lambda *a: case != 'wall'
    ui.nav_height_here = lambda _: 189.96 if case == 'floor' else 201.
    ui.is_mounted = ui.is_flying = lambda: case == 'mounted'
    ui.is_combo = lambda: case == 'preexisting' or (ui.step in (2, 3) and case in ('combat', 'repair', 'silent',
                                                                                'avoid', 'only_combo'))
    ui.is_auto_fighting = lambda: False
    ui.field_special_kibo = lambda: 'special' if case == 'special' and ui.step == 1 else None
    ui.field_kibo_plates = lambda: [object()] if case == 'wild' or (case == 'late_plate' and ui.step == 2) else []
    ui.field_fight.return_value = 'avoid' if case == 'avoid' else 'win'
    ui.step = 0

    def frames(**kw):
        for ui.step in range(6):
            ui.device.image[120:280, 240:420] = 15 if case == 'frozen' else ui.step * 40
            yield None

    def locate(frame, rotation):
        assert rotation
        point = guard.STANCE
        if case == 'wrong_position':
            point = (251.7, 237.8)
        if case == 'drift' and ui.step % 2:
            point = (250.97, 238.93)
        return SimpleNamespace(position=point, local=case != 'global', plane=101000 if case == 'plane' else 100000,
                               similarity=.52 if case == 'weak' else .96, inlier=.75,
                               camera=175. if case == 'camera' else 80., rotation=20. if case == 'facing' else 126.)

    def objectives(_):
        if case == 'aggregate':
            return [_row('修复石柱0/3')]
        cleared = ((case == 'precleared') or (case == 'confirmed' and ui.step >= 2)
                   or (case == 'combat' and ui.step >= 4) or (case == 'single' and ui.step == 5))
        return [_row(f'{title}{int((not i and cleared) or (i == 1 and case == "other"))}/1', (121, 260 + 26 * i))
                for i, title in enumerate(goals)]

    def rows(_):
        if case == 'repair' and ui.step >= 4:
            return [_row('修复', (809, 364))]
        act = _row('调查详情' if case == 'text' else '调查', (809, 340 if case == 'offset' else 364))
        pin = _row('2m' if case == 'far' else '1m', (767, 410 if case == 'marker' else 491))
        if case == 'extra':
            return [act, pin, _row('对话')]
        return [act] if case == 'missing' else [act, pin]

    def bars(_):
        active = case == 'preexisting' or (ui.step in (2, 3) and case in ('combat', 'repair', 'silent',
                                                                          'avoid', 'only_bar'))
        return [object()] if active else []

    ui.loop = frames
    ui.minimap.update = locate
    monkeypatch.setattr(guard, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(altar, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(guard, 'enemy_bars', bars)
    monkeypatch.setattr(guard, '_close_plate', lambda _: case == 'close')
    monkeypatch.setattr(guard, 'boss_hp_ratio', lambda _: .9 if case == 'boss' else None)
    monkeypatch.setattr(guard, 'boss_active_layer_ratio', lambda _: .3 if case == 'layered' else None)
    monkeypatch.setattr(altar.OCR_ALTAR_ROWS_CN, 'detect_and_ocr', objectives)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    if case == 'nearby':
        monkeypatch.setattr(guard, 'load_objects', lambda _: SimpleNamespace(objects={
            'challenge': [[252.4, 238.7, 201.2, 1200230, 6040000]], 'npc': [[251., 239., 201., 0, 1]]}))
    return ui, child, goals


@pytest.mark.parametrize('bad', [
    'gate', 'wall', 'mounted', 'floor', 'camera', 'facing', 'drift', 'wrong_position', 'plane', 'global', 'weak',
    'frozen', 'special', 'wild', 'close', 'boss', 'layered', 'preexisting', 'precleared', 'other', 'aggregate',
    'text', 'offset', 'far', 'marker', 'extra', 'missing', 'nearby', 'progress',
])
def test_10213_only_the_measured_first_pillar_can_be_investigated(monkeypatch, bad):
    ui, child, goals = _session(monkeypatch, bad)
    assert altar._child(ui, child, int(bad == 'progress'), goals) in (FAILED, SKIP)
    assert not ui.clicks and not ui.moves
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('case', [
    'unchanged', 'confirmed', 'single', 'only_combo', 'only_bar', 'silent', 'avoid', 'combat', 'repair', 'late_plate',
])
def test_10213_one_investigation_needs_subsequent_guard_or_parent_evidence(monkeypatch, case):
    ui, child, goals = _session(monkeypatch, case)
    expected = {'confirmed': DONE, 'combat': DONE, 'repair': DONE, 'late_plate': SKIP, 'avoid': SKIP}
    assert altar._child(ui, child, 0, goals) == expected.get(case, FAILED)
    assert ui.clicks == ['调查'] and not ui.moves
    assert ui.field_fight.call_count == int(case in ('silent', 'avoid', 'combat', 'repair'))
    if ui.field_fight.called:
        ui.field_fight.assert_called_once_with(provoke=False, timeout=7., shiny_action='abort')
    ui._mg_claim_all_rewards.assert_not_called()


def test_10213_investigation_alone_never_confirms_a_parent_repair(monkeypatch):
    ui, child, goals = _session(monkeypatch, 'unchanged')
    ui._mg_move_to = Mock(return_value=True)
    monkeypatch.setattr(altar, '_walk', lambda *args: True)
    monkeypatch.setattr(altar, '_count', lambda *args, **kw: 0)
    assert altar.altar(ui, minigame_spec(10202)) == FAILED
    assert ui.clicks == ['调查'] and not ui.chest_count
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
