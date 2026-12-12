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


def test_pl10220_bird_uses_head_and_attached_statue_not_wings():
    import numpy as np
    from tasks.explore.minigames.totem import carrier

    frame = np.full((720, 1280, 3), 134, dtype=np.uint8)
    frame[143:177, 490:508] = (243, 181, 108)
    assert carrier(frame) is None
    frame[182:268, 467:536] = 37
    assert carrier(frame) == (498, 160)
    frame[143:177, 750:768] = (243, 181, 108)
    frame[182:268, 727:796] = 37
    assert carrier(frame) is None


def test_pl10220_waits_for_inward_pass_and_accounts_for_latency():
    from tasks.explore.minigames.totem import crossing_delay

    assert crossing_delay((9.92, 459, 86), (10.44, 528, 169), .375) == pytest.approx(.042, abs=.002)
    assert crossing_delay((13.89, 457, 106), (14.34, 500, 167), .440) == pytest.approx(.107, abs=.002)
    assert crossing_delay((0., 794, 44), (.6, 830, 144), .26) is None
    assert crossing_delay((0., 830, 144), (.4, 773, 57), .26) is None
    assert crossing_delay((0., 830, 144), (1.1, 773, 160), .26) is None
    assert crossing_delay((0., 830, 144), (.5, 649, 112), .26) is None


def test_stack_never_places_again_before_count_has_advanced(monkeypatch):
    from tasks.explore.minigames import totem

    ui = MagicMock()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda a: a in (totem.MG_TOTEM_CHECK, totem.MG_TOTEM_PLACE)
    ui.loop.side_effect = lambda **kw: range(11)
    monkeypatch.setattr(totem, 'stack_count', lambda *args: 0)
    monkeypatch.setattr(totem, 'carrier', lambda image: (500, 167))
    monkeypatch.setattr(totem, 'crossing_delay', lambda *args: .17)
    assert totem.play_totem(ui, minigame_spec(10220)) == FAILED
    ui.device.touch_send.assert_called_once()
    commands = ui.device.touch_send.call_args.kwargs['builder'].commands
    assert commands[:2] == ['w 170\n', 'd 0 1039 531 100\n']
    ui.device.screenshot_interval_set.assert_called_with()


def test_stack_pause_only_ends_after_both_verified_controls():
    from tasks.explore.minigames import totem

    ui = MagicMock()
    active = {totem.MG_TOTEM_PAUSED}
    ui.appear.side_effect = lambda a: a in active
    assert not totem.close_paused_challenge(ui)
    active.add(POPUP_CONFIRM)
    active.add(totem.MG_TOTEM_END)
    assert not totem.close_paused_challenge(ui)
    active.remove(POPUP_CONFIRM)
    assert totem.close_paused_challenge(ui)
    ui.appear_then_click.assert_called_once_with(totem.MG_TOTEM_END, interval=2.)


def test_pl10220_must_account_for_horizontal_carry_before_the_downstroke():
    from tasks.explore.minigames.totem import crossing_delay

    before = (13.73, 788, 64)
    turn = (14.13, 840, 124)
    late = (14.52, 802, 184)
    # This first shot overshot the tower by 149px at the old 234ms delay.
    assert crossing_delay(turn, late, .779) is None
    assert crossing_delay(before, turn, .794) == pytest.approx(.138, abs=.005)
    assert crossing_delay((13.73, 495, 64), (14.13, 458, 124), .794) == pytest.approx(.138, abs=.005)
    assert crossing_delay((13.73, 788, 124), (14.13, 840, 124), .794) is None
