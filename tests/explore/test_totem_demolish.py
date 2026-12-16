"""Phase 2 of a standing tower: take it down only below gold, with its chests opened and the panel counted."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from module.config.config_file import ConfigFile
from tasks.explore.minigames import totem_demolish as dem
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_DIALOG, OCR_MG_INTERACT
from tasks.map.route.record import RouteRecord


def _record(tmp_path, pid, status='done', **rewards):
    record = RouteRecord(ConfigFile('t', 'route', folder=str(tmp_path)))
    entry = {'status': status, 'time': 1, 'until': None, 'fails': 0}
    if rewards:
        entry['rewards'] = rewards
    record.entries[minigame_spec(pid).to_route_target().key] = entry
    return record


def _panel(tmp_path, plane, region, count):
    ConfigFile('t', 'explore_panel', folder=str(tmp_path)).save({'version': 1, 'planes': {str(plane): {
        'regions': {str(region): {'challenge': [count, 25]}}}}})


@pytest.mark.parametrize('case', [
    'ok', 'unfinished', 'no_chest', 'route_chest', 'panel_dropped', 'panel_up', 'no_panel', 'gold_flag',
    'gold_round', 'checked_10220', 'jp', 'pillow', 'unknown_best',
])
def test_only_a_finished_below_gold_tower_with_its_chests_may_come_down(tmp_path, monkeypatch, case):
    """Coordinator 12-15: (a) best below gold, (b) round played to its end with chests opened, (c') the
    region's panel count did not drop since that round ended."""
    pid = {'checked_10220': 10220, 'pillow': 20100, 'unknown_best': 10222}.get(case, 10224)
    monkeypatch.setattr(dem, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    spec = minigame_spec(pid)
    record = _record(tmp_path, pid, status='failed',
                     **({'gold': True} if case == 'gold_flag' else {'opened': 1} if case == 'route_chest' else {}))
    ui = SimpleNamespace(_active_route_record=record)
    if case != 'no_panel':
        _panel(tmp_path, spec.plane, spec.region, 21)
    if case not in ('unfinished', 'unknown_best'):
        dem.remember_stack(ui, spec, 11 if case == 'gold_round' else 6,
                           opened=0 if case in ('no_chest', 'route_chest') else 2)
    if case in ('panel_dropped', 'panel_up'):
        _panel(tmp_path, spec.plane, spec.region, 20 if case == 'panel_dropped' else 22)
    assert dem.may_demolish(ui, spec) is (case in ('ok', 'route_chest', 'panel_up'))


def test_chest_mark_is_cleared_by_a_new_round(tmp_path):
    ui = SimpleNamespace(_active_route_record=_record(tmp_path, 10224))
    spec = minigame_spec(10224)
    assert not dem.chests_checked(ui, spec)
    dem.mark_chests_checked(ui, spec)
    assert dem.chests_checked(ui, spec)
    dem.remember_stack(ui, spec, 8)
    assert not dem.chests_checked(ui, spec) and dem.recorded_best(ui, spec) == 8


def test_stacked_best_is_kept_beside_the_route_record(tmp_path):
    ui = SimpleNamespace(_active_route_record=_record(tmp_path, 10222))
    spec = minigame_spec(10222)
    assert dem.recorded_best(ui, spec) is None
    dem.remember_stack(ui, spec, 9)
    dem.remember_stack(ui, spec, 7)
    assert dem.recorded_best(ui, spec) == 9
    # The logged 6/14 of 10224 stands until a better round replaces it.
    assert dem.recorded_best(ui, minigame_spec(10224)) == 6


def _row(text, y=364):
    return SimpleNamespace(ocr_text=text, center=(808, y), score=1., button=text)


@pytest.mark.parametrize('case', ['ok', 'chest', 'single', 'unknown_dialog', 'titled_dialog', 'stays'])
def test_demolish_taps_the_sole_row_twice_read_and_needs_the_build_row_back(monkeypatch, case):
    ui = MagicMock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = True
    ui.is_field_combat.return_value = False
    state = SimpleNamespace(dialog=case in ('unknown_dialog', 'titled_dialog'))
    ui.appear.side_effect = lambda button, **kw: button == POPUP_CONFIRM and state.dialog and ui.device.click.called
    ui.appear_then_click.side_effect = lambda *a, **kw: setattr(state, 'dialog', False) or True
    ui.loop.side_effect = lambda **kw: iter(range(1 if case == 'single' else 5))
    monkeypatch.setattr(dem, '_entry', lambda *a: (None, None))

    def rows(_):
        if not ui.device.click.called:
            return [_row(dem.DEMOLISH)] + ([_row('宝箱', 412)] if case == 'chest' else [])
        return [_row(dem.DEMOLISH if case == 'stays' else dem.BUILD)]

    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    title = '拆除祖赞卡之梯' if case == 'titled_dialog' else '重置进度'
    monkeypatch.setattr(OCR_MG_DIALOG, 'detect_and_ocr', lambda _: [SimpleNamespace(ocr_text=title, center=(640, 250))])
    assert dem.demolish(ui, minigame_spec(10224)) is (case in ('ok', 'titled_dialog'))
    if case in ('chest', 'single'):
        ui.device.click.assert_not_called()
    else:
        ui.device.click.assert_called_once_with(dem.DEMOLISH)
    if case == 'unknown_dialog':
        ui.appear_then_click.assert_not_called()
        ui.device.key_back.assert_called_once()
    if case == 'titled_dialog':
        ui.appear_then_click.assert_called_once_with(POPUP_CONFIRM, interval=2.)


@pytest.mark.parametrize('gate', [True, False])
def test_stack_solver_rebuilds_only_after_a_gated_demolish(monkeypatch, gate):
    from tasks.explore.minigames import totem
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.world.world import FAILED

    spec = minigame_spec(10224)
    ui = MagicMock()
    ui._t16_start.side_effect = [False, True]
    monkeypatch.setattr(totem, 'standing_tower', lambda _: (True, False))
    monkeypatch.setattr(dem, 'chests_checked', lambda *a: True)
    monkeypatch.setattr(dem, 'may_demolish', lambda *a: gate)
    knock = MagicMock(return_value=True)
    monkeypatch.setattr(dem, 'demolish', knock)
    monkeypatch.setattr(totem, 'inspect_totem', lambda _: None)
    assert WorldMinigames.solve_t16_zuzanka_stack(ui, spec) == FAILED
    assert knock.call_count == int(gate)
    assert ui._t16_start.call_count == (2 if gate else 1)
