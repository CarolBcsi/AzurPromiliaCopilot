"""Reproduce the head measurements and timestamped release decisions of PL10220."""
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import rewards, totem
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.totem import carrier, crossing_delay
from tasks.map.world.world import DONE, FAILED


def _sunlit():
    image = np.full((720, 1280, 3), 135, np.uint8)
    image[99:134, 829:849] = (244, 179, 105)
    # A pale wing connects to the head under the wider hue threshold.
    image[111:117, 849:865] = (226, 190, 160)
    image[144:213, 819:859] = (218, 147, 106)
    image[144:213, 819:830] = (61, 43, 42)
    return image


def test_sunlit_carrier_requires_a_shaded_wooden_figure_under_the_head():
    image = _sunlit()
    assert carrier(image) == pytest.approx((839, 116), abs=1.)
    image[144:213, 819:830] = (218, 147, 106)
    assert carrier(image) is None
    image[144:213, 819:859] = (138, 140, 141)
    assert carrier(image) is None


def test_dim_carrier_has_a_smaller_head_but_two_heads_are_ambiguous():
    image = np.full((720, 1280, 3), 135, np.uint8)
    image[108:137, 830:846] = (195, 160, 115)
    image[108:112, 830:846] = 135
    image[108:112, 836:841] = (195, 160, 115)
    image[151:225, 811:861] = (56, 38, 42)
    assert carrier(image) == pytest.approx((838, 124), abs=1.)
    image[:, 396:486] = image[:, 798:888]
    assert carrier(image) is None


@pytest.mark.parametrize('before, point, interval, expected', [
    ((810, 48), (840, 106), .393, .223),
    ((821, 59), (837, 124), .278, .223),
    ((811, 52), (839, 118), .370, .183),
    ((475, 62), (466, 144), .502, None),
    ((746, 71), (838, 143), .422, .020),
    ((762, 47), (836, 86), .443, .286),
    ((792, 45), (837, 124), .475, .076),
    ((821, 58), (831, 140), .526, None),
    ((737, 75), (837, 144), .460, None),
    ((481, 32), (459, 101), .382, .126),
])
def test_071702_release_windows(before, point, interval, expected):
    # The counter records all ten attempts. The three immediate releases
    # missed, and the final rightward pass overshot. Keep the six scoring arcs.
    lag = min(.40, .75 * interval) + (.63 if point[0] < 645 else .50)
    delay = crossing_delay((0., *before), (interval, *point), lag)
    if expected is None:
        assert delay is None
    else:
        assert delay == pytest.approx(expected, abs=.002)


def test_turn_at_almost_the_same_x_still_needs_consistent_vertical_travel():
    assert crossing_delay((0., 837, 66), (.34, 840, 118), .78) is not None
    assert crossing_delay((0., 837, 119), (.34, 840, 118), .78) is None
    assert crossing_delay((0., 837, 35), (.1, 840, 118), .78) is None
    assert crossing_delay((0., 460, 71), (.34, 840, 118), .78) is None


@pytest.mark.parametrize('before, head, dt, interval, observed', [
    ((762, 68), (821, 77), .318, .333, 1.290),
    ((703, 94), (827, 83), .452, .363, 1.218),
])
def test_10219_right_approach_predicts_later_centre_crossing(before, head, dt, interval, observed):
    # Uninterrupted passes 117->118 and 209->210. Neither has a
    # sufficient downstroke. Interpolate the actual later x=645 frame.
    first, second = (0., *before), (dt, *head)
    carry = .75 * interval + .50
    assert crossing_delay(first, second, carry) is None
    delay = totem._right_approach_delay(first, second, interval)
    assert .10 <= delay <= .52
    assert delay + carry == pytest.approx(observed, abs=.04)


@pytest.mark.parametrize('before, head, dt, interval', [
    (None, (821, 77), .318, .333),
    ((762, 68), (821, 77), .55, .333),
    ((762, 68), (821, 77), .318, .45),
    ((762, 68), (821, 77), .318, .21),
    ((762, 68), (821, 77), .318, .25),  # would need more than .52s
    ((762, 68), (821, 130), .318, .333),
    ((762, 95), (821, 89), .318, .333),
    ((762, 70), (821, 61), .318, .333),
    ((821, 77), (762, 68), .318, .333),
    ((535, 68), (477, 77), .318, .333),
    ((740, 45), (835, 122), .614, .687),  # PL10221 late last attempt
])
def test_right_approach_rejects_bad_motion_or_stale_prediction(before, head, dt, interval):
    previous = (0., *before) if before else None
    assert totem._right_approach_delay(previous, (dt, *head), interval) is None


@pytest.mark.parametrize('board, lang, issue', [
    (10219, 'cn', None), (10221, 'cn', None), (10221, 'jp', None), (10222, 'cn', None),
    (10221, 'cn', 'pause'), (10221, 'cn', 'stale'), (10221, 'cn', 'no_count'),
    (10221, 'cn', 'unconfirmed'), (10221, 'cn', 'missing_head'),
])
def test_10221_early_approach_still_requires_two_active_frames_and_a_confirmed_count(
        monkeypatch, board, lang, issue):
    from types import SimpleNamespace

    ui = Mock()
    ui.is_in_main.return_value = ui.appear.return_value = ui.handle_guide_card.return_value = False
    now = [0.]

    def frames(**kw):
        for i, dt in enumerate((.3, .3, .331, .403, .34, .403)):
            ui.frame = i
            now[0] += 1.1 if i == 3 and issue == 'stale' else dt
            yield None

    def head(_):
        if ui.frame == 2 and issue == 'missing_head':
            return None
        return (751, 64) if ui.frame == 2 else (814, 68)

    def count(*args):
        return None if issue == 'no_count' or (issue == 'unconfirmed' and ui.frame == 1) else 0

    ui.loop.side_effect = frames
    monkeypatch.setattr(totem, 'game_lang', lambda: lang)
    monkeypatch.setattr(totem, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(totem, 'running', lambda _: not (issue == 'pause' and ui.frame == 3))
    monkeypatch.setattr(totem, 'stack_count', count)
    monkeypatch.setattr(totem, 'carrier', head)
    assert totem.play_totem(ui, minigame_spec(board)) == FAILED
    # A single pair of heads no longer releases on the CN tower boards: the fitted right turn
    # needs three samples of one flight (totem_phase.CarrierTrack).
    ui.device.touch_send.assert_not_called()
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()
    ui.device.screenshot_interval_set.assert_called_with()


def _panel(*, header=153, exit_top=590):
    frame = np.zeros((720, 1280, 3), np.uint8)
    if header:
        image = totem.get_button(totem.MG_LINK_RESULT_HEADER).templates[0].image
        frame[header:header + 22, 558:721] = image
    if exit_top:
        image = totem.get_button(totem.MG_CLOUD_RESULT_EXIT).templates[0].image
        frame[exit_top:exit_top + 56, 363:409] = image
    return frame


def test_071702_stack_exit_uses_the_shifted_door_not_the_retry_button():
    assert tuple(totem._result_exit(_panel()).button) == (425, 605, 540, 631)
    assert totem._result_exit(_panel(header=None)) is None
    assert totem._result_exit(_panel(exit_top=None)) is None
    assert totem._result_exit(_panel(header=185, exit_top=555)) is None
    assert totem._result_exit(None) is None


@pytest.mark.parametrize('score, stack, expected', [
    ('6', '6/10', 6), ('07', '7／10', 7), ('0', '0/10', 0),
    ('7', '6/10', None), ('7', '7/12', None), ('11', '11/10', None),
    ('7', '7110', None), ('7', '', None), ('7?', '7/10', None),
])
def test_071702_current_score_must_agree_with_the_stack_counter(monkeypatch, score, stack, expected):
    monkeypatch.setattr(totem.OCR_STACK_SCORE, 'ocr_single_line', lambda _: score)
    monkeypatch.setattr(totem.OCR_STACK_RESULT, 'ocr_single_line', lambda _: stack)
    assert totem._stack_score(None, 10) == expected


@pytest.mark.parametrize('readings, clicks, collect, outcome', [
    ([6, 6, 'main'], 1, 'low', FAILED),
    ([6, 7, 7, 'main'], 1, True, DONE),
    ([7, 7, 7, 'main'], 1, True, DONE),
    ([7, 7, 'popup'], 1, False, FAILED),
    ([7, 7], 1, False, FAILED),
    ([7, 'popup', 7, 'main'], 0, False, FAILED),
    ([7, None, 7, 'main'], 0, False, FAILED),
    ([7, 'animation', 7, 'main'], 0, False, FAILED),
    ([6, 7, 'main'], 0, False, FAILED),
])
def test_stack_result_requires_two_matching_reads_and_exit_to_world(
        monkeypatch, readings, clicks, collect, outcome):
    ui = Mock()
    spec = minigame_spec(10220)
    panel = _panel()
    ui.appear.side_effect = lambda a: a == totem.POPUP_CONFIRM and ui.state == 'popup'
    ui.is_in_main.side_effect = lambda: ui.state == 'main'

    def frames(**kw):
        for ui.state in readings:
            ui.device.image = None if ui.state == 'animation' else panel
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(totem, '_stack_score', lambda *args: ui.state)
    claim = Mock(side_effect=lambda ui, spec, gold: DONE if gold else FAILED)
    monkeypatch.setattr(rewards, 'collect_result', claim)
    assert totem._finish_stack(ui, spec, 10) == outcome
    assert ui.device.click.call_count == clicks
    if clicks:
        assert tuple(ui.device.click.call_args.args[0].button) == (425, 605, 540, 631)
    if collect:
        # A lower result still opens its own chests.
        claim.assert_called_once_with(ui, spec, gold=collect is True)
    else:
        claim.assert_not_called()
    ui.device.key_back.assert_not_called()


def test_071702_last_attempt_transitions_to_settlement_without_a_tenth_hud_update(monkeypatch):
    ui = Mock()
    spec = minigame_spec(10220)
    ui.loop.side_effect = lambda **kw: range(32)
    ui.appear.side_effect = lambda a: a in (totem.MG_TOTEM_CHECK, totem.MG_TOTEM_PLACE)
    ui.is_in_main.return_value = False
    counts = iter(i for i in range(10) for _ in range(2))
    monkeypatch.setattr(totem, 'stack_count', lambda *a: next(counts))
    monkeypatch.setattr(totem, 'carrier', lambda _: (840, 106))
    monkeypatch.setattr(totem, 'crossing_delay', lambda *a: .22)
    finish = Mock(return_value=FAILED)
    monkeypatch.setattr(totem, '_finish_stack', finish)
    assert totem.play_totem(ui, spec) == FAILED
    assert ui.device.touch_send.call_count == 10
    finish.assert_called_once_with(ui, spec, 10)
    ui.device.screenshot_interval_set.assert_called_with()
