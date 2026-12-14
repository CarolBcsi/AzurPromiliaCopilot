"""Verify the second and third awards even when both were opened by the wood lid."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import escort
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_escort import _ui


@pytest.mark.parametrize('bad', [
    None, 'late', 'no_first', 'popup', 'single', 'hidden', 'stays', 'no_recheck', 'moved', 'other',
])
def test_20114_iron_then_two_rows_at_wood_still_need_all_three_openings(monkeypatch, bad):
    spec = minigame_spec(20114)
    ui = _ui(spec)
    ui.chest_count = 8
    ui.is_field_combat = lambda: False
    ui.appear = lambda a, **kw: a == escort.POPUP_CONFIRM and bad == 'popup' and ui.lid == 2
    ui.lid = 0
    ui.map_mount = False
    monkeypatch.setattr(escort, 'game_lang', lambda: 'jp' if bad == 'other' else 'cn')
    stops = iter([(-148.98, 287.94), (-144.06, 289.57), (-149.84, 288.7)])

    def move(*a, **kw):
        ui.lid += 1
        ui.minimap.position = next(stops)
        return ui.lid == 2

    ui._mg_move_to = move
    ui.loop = lambda **kw: range(14)
    ui.interact_until_gone = Mock(side_effect=lambda *a, **kw: bad != 'no_first')
    ui.taps = ui.reads = 0

    def rows(*a):
        if ui.lid < 3 or bad == 'single':
            return [SimpleNamespace(center=(809, 364), button='first')]
        ui.reads += 1
        at = 0 if bad == 'stays' else ui.taps
        if bad == 'hidden' and at == 1:
            return []
        if bad == 'no_recheck' and at == 2:
            at = 1
        return [SimpleNamespace(center=(809, y), button='chest') for y in [(340, 389), (364,), ()][at]]

    def click(button):
        assert button == 'chest'
        ui.taps += 1
        if bad == 'moved':
            ui.minimap.position = (-146., 290.)

    ui.interact_rows = rows
    ui.device.click = click
    result = escort._herd_rewards(ui, spec, bad != 'late')
    assert result == (DONE if bad is None else FAILED)
    if bad in (None, 'late'):
        assert ui.chest_count == 11 and ui.taps == 2
        ui.interact_until_gone.assert_called_once()
    else:
        assert ui.chest_count < 11


@pytest.mark.parametrize('pid', [12039, 20114])
def test_only_gold_or_three_distinct_rewards_can_finish_a_herd(monkeypatch, pid):
    spec = minigame_spec(pid)
    ui = _ui(spec)
    ui.map_mount = False
    monkeypatch.setattr(escort, 'game_lang', lambda: 'cn')
    results = iter([False, True, True])
    ui.interact_until_gone = lambda *a, **kw: next(results)
    assert escort._herd_rewards(ui, spec, True) == FAILED
    assert ui.chest_count == 2
