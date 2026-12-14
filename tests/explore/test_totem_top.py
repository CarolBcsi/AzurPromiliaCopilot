"""Reproduce the two towers that drifted left while the carrier kept its original trajectory."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import totem, totem_top
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED


@pytest.fixture(autouse=True)
def cn(monkeypatch):
    monkeypatch.setattr(totem_top, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(totem_top, 'time', SimpleNamespace(perf_counter=lambda: 0.))


def _texture(seed, h, w):
    return np.random.default_rng(seed).integers(18, 123, (h, w, 1), dtype=np.uint8)


def _frame(x, head, *, owl=False):
    image = np.full((720, 1280, 3), 28, np.uint8)
    if owl:
        image[541:614, x-28:x+28] = _texture(90, 73, 56)
    else:
        image[525:609, x-20:x+20] = _texture(11, 84, 40)
    u, v = head
    image[v-12:v+12, u-12:u+12] = (244, 179, 105)
    image[v+42:v+115, u-28:u+28] = _texture(90, 73, 56)
    return image


def _opening():
    tracker = totem_top.TowerTop.for_board(minigame_spec(10223))
    a = (0., 763, 48)
    b = (.489, 836, 86)
    assert tracker.observe(_frame(647, a[1:]), 0, None, a, .51, None) is None
    assert tracker.observe(_frame(647, b[1:]), 0, a, b, .446, .284) == .284
    assert tracker.initial is not None
    return tracker


@pytest.mark.parametrize('pl', [10219, 10220, 10221, 10222, 10223, 10224, 20100])
def test_only_measured_cn_boards_can_adjust_a_release(monkeypatch, pl):
    spec = minigame_spec(pl)
    assert bool(totem_top.TowerTop.for_board(spec)) == (pl in (10223, 10224))
    assert totem_top.TowerTop.for_board(replace(spec, int_param='TargetMaxCount#1')) is None
    monkeypatch.setattr(totem_top, 'game_lang', lambda: 'jp')
    assert totem_top.TowerTop.for_board(spec) is None


@pytest.mark.parametrize('left,right,delay,expected', [
    ((620, 525), (620, 525), .128, .209),  # 10223 #2
    ((600, 526), (600, 526), .393, .513),
    ((570, 547), (569, 547), .426, .520),
    ((575, 544), (574, 545), .283, .403),
    ((594, 529), (594, 529), .427, .520),
    ((621, 522), (621, 522), .148, .226),  # 10224 #7
    ((611, 524), (609, 524), .457, .520),
    ((597, 526), (598, 526), .208, .328),
    ((647, 525), (647, 525), .265, .265),
    ((610, 543), (605, 544), .334, .334),
    (None, (590, 525), .23, .23),
    ((535, 525), (533, 525), .23, .23),
])
def test_delays_follow_two_agreeing_top_centres_and_stay_under_the_original_cap(left, right, delay, expected):
    assert totem_top._shift(left, right, delay) == pytest.approx(expected, abs=.001)


@pytest.mark.parametrize('issue', [
    'flat', 'owl', 'missing', 'uniform', 'partial', 'two', 'drift', 'wrong_height', 'unknown', 'old', 'frozen',
    'other_side', 'small', 'no_delay', 'late', 'pause', 'slow_read', 'slow_match', 'cost', 'wrong_clock',
])
def test_only_a_verified_right_return_can_change_timing(monkeypatch, issue):
    tracker = _opening()
    before = (2., 821, 81)
    sample = (2.31, 838, 138)
    if issue == 'other_side':
        before, sample = (2., 476, 81), (2.31, 458, 138)
    owl = issue in ('owl', 'partial')
    a = _frame(620, before[1:], owl=owl)
    b = _frame(620, sample[1:], owl=owl)
    delay, interval = .128, .312
    if issue == 'missing':
        a[470:640] = 0
    if issue == 'uniform':
        tracker.initial.fill(32)
    if issue == 'partial':
        b[594:614] = 0
    if issue == 'two':
        b[525:609, 676:716] = b[525:609, 600:640]
    if issue == 'drift':
        b = _frame(612, sample[1:])
    if issue == 'wrong_height':
        b[470:640] = np.roll(b[470:640], 11, axis=0)
    if issue == 'unknown':
        tracker.initial = None
    if issue == 'old':
        before = (1.7, 821, 81)
    if issue == 'frozen':
        b = a.copy()
    if issue == 'small':
        b = b[::2, ::2]
    if issue == 'no_delay':
        delay = None
    if issue == 'late':
        delay = .04
    if issue == 'slow_read':
        interval = .462
    assert tracker.observe(a, 1, None, before, interval, None) is None
    if issue == 'pause':
        before = None
    if issue == 'wrong_clock':
        before = (2.01, 821, 81)
    if issue in ('slow_match', 'cost'):
        values = iter((0., .12 if issue == 'slow_match' else .016))
        monkeypatch.setattr(totem_top.time, 'perf_counter', lambda: next(values))
    result = tracker.observe(b, 1, before, sample, interval, delay)
    if issue in ('flat', 'owl', 'cost'):
        assert result == pytest.approx(.193 if issue == 'cost' else .209, abs=.001)
    else:
        assert result == delay


@pytest.mark.parametrize('issue', ['none', 'pause', 'stale', 'counter', 'popup', 'no_head', 'gold'])
def test_play_totem_retains_prompt_and_count_gates_without_marking_a_score(monkeypatch, issue):
    ui = Mock()
    ui.is_in_main.return_value = ui.handle_guide_card.return_value = False
    ui.appear.side_effect = lambda _: issue == 'popup' and ui.index == 7
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(totem, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(totem, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(totem, 'running', lambda _: issue != 'pause' or ui.index != 7)
    counts = iter([0, 0, 1, 0 if issue == 'counter' else 1, None, None])
    monkeypatch.setattr(totem, 'stack_count', lambda *args: next(counts))
    monkeypatch.setattr(totem, 'carrier', lambda _: None if issue == 'no_head' and ui.index == 7 else ui.head)
    monkeypatch.setattr(totem, '_finish_stack', Mock(side_effect=AssertionError))

    def frames(**kw):
        for i in range(8):
            ui.index = i
            ui.head = ((763, 48), (836, 86), (821, 81), (838, 138))[i // 4 * 2 + i % 2]
            ui.device.image = _frame(647 if i < 4 else 620, ui.head)
            clock.now += 1.1 if issue == 'stale' and i == 7 else .446 if i < 4 else .312
            yield

    ui.loop.side_effect = frames
    # PL10223 now waits for a fitted right turn (test_totem_phase). The single-pair gates
    # remain on PL10220, whose tower already earned gold.
    spec = minigame_spec(10220)
    assert totem.play_totem(ui, spec) == FAILED
    delays = [call.kwargs['builder'].delay - 45 for call in ui.device.touch_send.call_args_list]
    assert len(delays) == (2 if issue in ('none', 'gold') else 1)
    assert delays[0] == pytest.approx(284, abs=1.)
    if len(delays) == 2:
        assert delays[1] == pytest.approx(128, abs=1.)
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()
    totem._finish_stack.assert_not_called()
