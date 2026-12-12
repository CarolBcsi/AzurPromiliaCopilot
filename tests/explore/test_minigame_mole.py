"""Verify that T24 only opens at the actual sign and never attacks unidentified targets."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.explore.minigames import runner
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import DONE, FAILED, SKIP


def _session(monkeypatch, pl=12055):
    spec = minigame_spec(pl)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), image=None)
    ui.loop = lambda **kw: range(4)
    ui._mg_dismount = Mock()
    ui._mg_move_to = Mock(return_value=True)
    ui._mg_diag = Mock()
    ui.is_in_main = lambda: True
    ui.is_field_combat = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.appear = lambda b: False
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=spec.pos[:2], similarity=.96, inlier=.67))
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **kw: ('阅读', 'sign'))
    return ui, spec


@pytest.mark.parametrize('missing', [6040761, 6040770])
def test_unmapped_board_cannot_guess_entry_or_collect_rewards(monkeypatch, missing):
    ui, spec = _session(monkeypatch, 20267)
    broken = replace(spec, objects=tuple(o for o in spec.objects if o.spawner != missing))
    assert ui.solve_t24_pot_whack_wumi(broken) == SKIP
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl, sign', [
    (20267, (446.64, 1016.71, 252.084)),
    (20268, (330.53, 312.59, 204.855)),
])
def test_t24_recovered_sign_requires_arrival_before_reading(monkeypatch, pl, sign):
    ui, spec = _session(monkeypatch, pl)
    assert ui.solve_t24_pot_whack_wumi(spec) == FAILED
    assert ui._mg_move_to.call_args.args == (spec.plane, sign)
    ui.device.click.assert_not_called()
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=sign[:2], similarity=.96, inlier=.67)
    assert ui.solve_t24_pot_whack_wumi(spec) == FAILED
    ui.device.click.assert_called_once_with('sign')


@pytest.mark.parametrize('guard', ['special', 'plate', 'dialog', 'unrelated', 'one_frame', 'offsign', 'lost'])
def test_t24_sign_requires_two_safe_matching_readings(monkeypatch, guard):
    ui, spec = _session(monkeypatch)
    if guard == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    elif guard == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    elif guard == 'dialog':
        ui.appear = lambda b: b == POPUP_CONFIRM
    elif guard == 'unrelated':
        monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **kw: ('阅读详情', 'other'))
    elif guard == 'one_frame':
        ui.loop = lambda **kw: range(1)
    elif guard == 'offsign':
        ui, spec = _session(monkeypatch, 20015)  # Its sign is 17 m from the challenge anchor.
    else:
        ui._mg_move_to.return_value = False
    assert ui.solve_t24_pot_whack_wumi(spec) != DONE
    ui.device.click.assert_not_called()


def test_t24_special_guard_rechecked_after_sign(monkeypatch):
    ui, spec = _session(monkeypatch)
    ui.field_special_kibo = lambda: ('rare',) if ui.device.click.called else None
    assert ui.solve_t24_pot_whack_wumi(spec) == SKIP
    ui.device.click.assert_called_once_with('sign')
    ui._mg_diag.assert_not_called()


def test_t24_countdown_is_not_active_play(monkeypatch):
    ui, spec = _session(monkeypatch)
    assert ui.solve_t24_pot_whack_wumi(spec) == FAILED
    ui.device.click.assert_called_once_with('sign')
    ui._mg_diag.assert_not_called()
