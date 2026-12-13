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


@pytest.mark.parametrize('pl,total,goal', [
    (10219, 12, 9), (10221, 16, 13), (10222, 20, 17), (10223, 17, 14), (10224, 14, 11), (20100, 14, 11),
])
def test_totem_uses_each_boards_count_and_gold_threshold(monkeypatch, pl, total, goal):
    from tasks.explore.minigames import rewards, totem

    spec = minigame_spec(pl)
    assert spec.counts_for_exploration
    assert int(spec.parsed_params()['TargetMaxCount']) == total and spec.target_3star_score == goal
    assert len(spec.objects_by_tag('base')) == 1
    assert spec.objects_by_tag('chest_2')[0].spawner == 50030
    for score in [goal - 1, goal]:
        ui = MagicMock()
        ui.appear.return_value = False
        ui.loop.side_effect = lambda **kw: range(3)
        ui.is_in_main.side_effect = [False, False, True]
        monkeypatch.setattr(totem, '_result_exit', lambda _: object())
        monkeypatch.setattr(totem.OCR_STACK_SCORE, 'ocr_single_line', lambda _: str(score))
        monkeypatch.setattr(totem.OCR_STACK_RESULT, 'ocr_single_line', lambda _: f'{score}/{total}')
        collect = MagicMock(return_value=DONE)
        monkeypatch.setattr(rewards, 'collect_result', collect)
        assert totem._finish_stack(ui, spec, total) == (DONE if score == goal else FAILED)
        assert collect.call_count == int(score == goal)
        ui.device.click.assert_called_once()


@pytest.mark.parametrize('gap', ['pause', 'slow'])
@pytest.mark.parametrize('resumed', [[0, 0], [1, 1], [1, 0], [None, 0]])
def test_totem_discard_confirmed_count_and_arc_across_an_interruption(monkeypatch, gap, resumed):
    from tasks.explore.minigames import totem

    # 05:28 PL10220 frames 36-38 show the pause panel. Only two
    # active frames follow before the next pause at frame 41.
    ui = MagicMock()
    ui.is_in_main.return_value = ui.appear.return_value = False
    ui.handle_guide_card.return_value = False
    spec = minigame_spec(10219)
    now = [0.]

    def frames(**kw):
        for i in range(8 if gap == 'pause' else 7):
            now[0] += 1.8 if i == 3 and gap == 'slow' else .4
            ui.frame = i
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(totem, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(totem, 'running', lambda _: gap != 'pause' or ui.frame != 3)
    counts = iter([0, 0, *resumed, None, None])
    monkeypatch.setattr(totem, 'stack_count', lambda *args: next(counts))
    tracked = []

    def head(_):
        tracked.append(ui.frame)
        return (840, 106) if len(tracked) == 3 else (810, 48)

    monkeypatch.setattr(totem, 'carrier', head)
    assert totem.play_totem(ui, spec) == FAILED
    verified = [2, 6, 7] if gap == 'pause' else [2, 5, 6]
    assert tracked == (verified if resumed == [0, 0] else [2])
    assert ui.device.touch_send.call_count == int(resumed == [0, 0])
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()
