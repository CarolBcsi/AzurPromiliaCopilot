from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_DRAWER_CHECKED, MG_DRAWER_START, MG_TOTEM_TITLE
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.explore.minigames.totem import inspect_totem
from tasks.map.world.world import DONE, FAILED


def _drawer(rows):
    ui = MagicMock()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda a: a in (MG_TOTEM_TITLE, MG_DRAWER_START)
    ui.loop.side_effect = lambda **kwargs: range(len(rows))
    ui.match_multi.side_effect = [[SimpleNamespace(area=(835, y, 851, y + 16)) for y in frame] for frame in rows]
    return ui


@pytest.mark.parametrize('ticks, expected', [
    ([(308, 340, 372)] * 2, (0, 1, 2)),
    ([(308, 340)] * 2, (0, 1)),
    ([(308, 340, 372), (308, 340)], None),
    ([(308, 309, 340)] * 2, None),
    ([(308, 340, 400)] * 2, None),
    ([()] * 2, ()),
])
def test_totem_ticks_require_distinct_tiers_on_two_frames(ticks, expected):
    ui = _drawer(ticks)
    assert inspect_totem(ui) == expected
    assert ui.match_multi.call_args.args[0] == MG_DRAWER_CHECKED
    ui.device.click.assert_not_called()


def test_pl10220_closed_challenge_and_return_to_world_avoid_replay():
    ui = _drawer([(308, 340, 372)] * 2)
    ui.is_in_main.side_effect = lambda: ui.device.key_back.called
    ui._t16_start.return_value = True
    assert WorldMinigames.solve_t16_zuzanka_stack(ui, minigame_spec(10220)) == DONE
    ui.device.key_back.assert_called_once()
    ui.appear_then_click.assert_not_called()
    assert ui._mg_checked_totem == 10220


def test_totem_popup_not_a_build_screen():
    ui = _drawer([(308, 340, 372)] * 2)
    ui.appear.side_effect = lambda a: a in (POPUP_CONFIRM, MG_TOTEM_TITLE, MG_DRAWER_START)
    ui._t16_start.return_value = True
    assert WorldMinigames.solve_t16_zuzanka_stack(ui, minigame_spec(10220)) == FAILED
    ui.appear_then_click.assert_not_called()
    ui.device.click.assert_not_called()
