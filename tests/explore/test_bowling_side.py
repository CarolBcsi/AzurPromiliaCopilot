"""Verify the fan's measured yaw and the controller before each side roll."""
from dataclasses import replace

import pytest

from tasks.explore.minigames import bowling, bowling_side as side
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_bowling import _camera_frame, _lane_ui


@pytest.mark.parametrize('bad', [None, 'jp', 'other', 'stale'])
def test_sides_use_the_original_fan_and_side_rails_only(monkeypatch, bad):
    spec = minigame_spec(12035)
    if bad == 'jp':
        monkeypatch.setattr(side, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(20095)
    if bad == 'stale':
        spec = replace(spec, objects=tuple(o for o in spec.objects if o.idx != 23))
    expected = () if bad else pytest.approx((-40.68, 39.53), abs=.02)
    assert side._side_angles(spec) == expected


@pytest.mark.parametrize('begin', [0., -14.75, 8.25, 12.])
@pytest.mark.parametrize('gain', [.88, 1.35, 1.7])
def test_turns_remeasure_before_each_roll_and_revisit_the_weaker_side(monkeypatch, begin, gain):
    from tasks.explore.minigames import bowling_fan as fan

    plan = side.FanAim(minigame_spec(12035))
    sign = 1 if begin >= 0 else -1
    for remaining, score, floor in [(3, 0, 0), (2, 1, 0), (1, 4, 1)]:
        yaw = begin

        def turn(delta):
            nonlocal yaw
            assert abs(delta) <= 32.
            yaw += delta * gain

        def frames():
            for i in range(12):
                image = _camera_frame()
                image[300:355, 705:721] = 190 if i % 2 else 32
                yield image

        ui = _lane_ui(frames())
        ui.joystick.camera_turn.side_effect = turn
        monkeypatch.setattr(bowling, 'read_rolls', lambda *args: (score, remaining))
        monkeypatch.setattr(fan, 'fan_yaw', lambda *args: yaw)
        assert plan.aim(ui, remaining, floor) == (score, None, None)
        assert sign * (-1 if remaining == 2 else 1) * yaw == pytest.approx(40., abs=3.)
        ui.device.touch.down.assert_not_called()


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'lost', 'popup', 'no_control', 'world', 'replay', 'wrong_turn', 'missing_yaw',
    'unstable', 'score', 'nan', 'no_response', 'missed', 'slow',
])
def test_an_unknown_side_or_unverified_pan_never_licenses_a_roll(monkeypatch, bad):
    from tasks.explore.minigames import bowling_fan as fan

    plan = side.FanAim(minigame_spec(12035))
    frame = _camera_frame(overhead=bad == 'replay')
    frames = []
    for i in range(1 if bad == 'one' else 6):
        image = frame.copy()
        if bad != 'frozen':
            image[270:324, 302:340] = 200 if i % 2 else 20
        frames.append(image)
    ui = _lane_ui(frames)
    ui._mg_is_challenge_hud.return_value = bad != 'lost'
    ui.is_in_main.return_value = bad == 'world'
    if bad == 'popup':
        ui.appear.side_effect = lambda _: True
    if bad == 'no_control':
        ui.appear.side_effect = lambda _: False
    if bad == 'slow':
        from types import SimpleNamespace

        ticks = iter(range(0, 40, 2))
        monkeypatch.setattr(side, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    if bad == 'unstable':
        yaws = iter([39., 48.] * 3)
    else:
        yaws = iter([{'nan': float('nan'), 'missing_yaw': None, 'no_response': 0., 'missed': 0.}.get(bad, 39.)] * 6)
    monkeypatch.setattr(fan, 'fan_yaw', lambda *_: next(yaws))
    monkeypatch.setattr(bowling, 'read_rolls', lambda *_: (0, 2 if bad == 'wrong_turn' else 3))
    assert plan.aim(ui, 3, int(bad == 'score')) is None
    ui.device.touch.down.assert_not_called()
