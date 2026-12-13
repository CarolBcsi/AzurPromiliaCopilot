"""PL12055: the world menu vanishes but Escape still acts on the game session."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_TIMER
from tasks.explore.minigames import mole, runner
from tasks.explore.minigames.data import minigame_spec


def _mole_exit(monkeypatch, frames, readings):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), key_back=Mock(side_effect=AssertionError), image='game',
                                stuck_record_clear=Mock())

    def loop(**kwargs):
        for i, frame in enumerate(frames):
            ui.device.image = frame
            ui.now = i * 4.
            yield i

    ui.loop = loop
    ui.appear = lambda a: ((a in (MG_MOLE_GOAL, MG_MOLE_TIMER) and ui.device.image == 'game')
                           or (a == POPUP_CONFIRM and ui.device.image == 'confirm'))
    ui.is_in_main = lambda: ui.device.image == 'world'
    ui._mg_safe_exit = Mock(side_effect=AssertionError)
    monkeypatch.setattr(mole, '_clock_sample', Mock(side_effect=readings))
    monkeypatch.setattr(mole, '_failure_exit', lambda img: (365, 595, 408, 639) if img == 'result' else None)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    return ui


@pytest.mark.parametrize('readings, clears', [([62., 58.], 1), ([62., 62.], 0), ([62., 20.], 0), ([None, 58.], 0)])
def test_mole_skip_never_backs_out_of_world(monkeypatch, readings, clears):
    ui = _mole_exit(monkeypatch, ['game', 'game', 'result', 'result', 'result', 'world'], readings)
    assert mole.wait_mole_end(ui, minigame_spec(12055)) is True
    assert ui.device.stuck_record_clear.call_count == clears
    ui.device.click.assert_called_once()
    assert ui.device.click.call_args.args[0].name == 'T24_RESULT_EXIT'


def test_mole_inconclusive_results_never_click(monkeypatch):
    ui = _mole_exit(monkeypatch, ['result', 'other', 'result', 'confirm'], [])
    assert mole.wait_mole_end(ui, minigame_spec(12055)) is False
    ui.device.click.assert_not_called()
