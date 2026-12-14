"""T19 rolls aimed from the board data and the yaw kept from the transformation."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from tasks.explore.minigames import bowling, bowling_plan as plan
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff


def test_a_rail_in_front_stops_the_roll():
    barrels = [(0., 10.), (0., 12.)]
    assert plan._ray((0., 0.), 0., barrels, []) == [0, 1]
    assert plan._ray((0., 0.), 0., barrels, [(0., 11.)]) == [0]
    assert plan._ray((0., 0.), 0., barrels, [(0., 8.)]) == []
    # A divider beside the lane does not stop it
    assert plan._ray((0., 0.), 0., barrels, [(1., 8.)]) == [0, 1]


def test_20095_lanes_pass_beside_the_divider():
    # 'The straight throw hits the wooden rail': the old 8-barrel lane at 219.7° runs into the
    # Rebound0 divider 8.3 m out, in front of the two 4-barrel columns.
    lanes = plan.spec_plan(minigame_spec(20095))
    assert all(abs(angle_diff(lane, 219.7)) > 3. for lane, _, _, _ in lanes)
    assert sum(hits for _, hits, _, _ in lanes[:2]) >= minigame_spec(20095).target_3star_score


@pytest.mark.parametrize('pid', [12036, 20009, 20095, 20202, 20203])
def test_planned_rolls_can_reach_gold(pid):
    spec = minigame_spec(pid)
    lanes = plan.spec_plan(spec)
    assert 2 <= len(lanes) <= 3
    assert sum(hits for _, hits, _, _ in lanes) >= spec.target_3star_score
    assert all(650 <= plan.hold_ms(far) <= 1650 for _, _, _, far in lanes)


def test_12035_straight_rolls_reach_the_first_chest_only():
    # Its dividers stand in front of every column
    spec = minigame_spec(12035)
    lanes = plan.spec_plan(spec)
    assert spec.scores[0] <= sum(hits for _, hits, _, _ in lanes) < spec.target_3star_score
    no_barrels = replace(spec, objects=tuple(o for o in spec.objects if o.tag != 'blq'))
    assert plan.spec_plan(no_barrels) == []


@pytest.mark.parametrize('knocked, gold', [(2, False), (5, False), (6, True)])
def test_a_lower_tier_opens_its_chests_without_claiming_gold(monkeypatch, knocked, gold):
    from tasks.explore.minigames import rewards

    spec = minigame_spec(12036)
    ui = MagicMock()
    ui._mg_is_challenge_hud.return_value = False
    ui.is_in_main.return_value = True
    ui.appear.return_value = False
    ui.loop = lambda **kw: iter([None])
    calls = []
    monkeypatch.setattr(rewards, 'collect_result', lambda ui, spec, gold: calls.append(gold) or 'result')
    assert bowling.finish_bowling(ui, spec, 10, knocked) == 'result'
    assert calls == [gold]


def test_view_yaw_uses_the_cone_offset_and_rejects_a_weak_fix():
    fix = SimpleNamespace(position=(1., 2.), camera=10., local=True, similarity=.9, inlier=.6)
    assert plan.view_yaw(fix) == pytest.approx((10. + GotoController.CONE_OFFSET) % 360.)
    assert plan.cone_target(plan.view_yaw(fix)) == pytest.approx(10.)
    assert plan.view_yaw(SimpleNamespace(**{**vars(fix), 'similarity': .5})) is None
    assert plan.view_yaw(SimpleNamespace(**{**vars(fix), 'local': False})) is None
    assert plan.view_yaw(SimpleNamespace(**{**vars(fix), 'camera': None})) is None
    assert plan.view_yaw(None) is None


def _frame(value):
    return np.full((720, 1280, 3), value, np.uint8)


def _rear(monkeypatch, frames, states):
    ui = MagicMock()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda button, **kw: button == plan.MG_BOWLING_ROLL
    ui._mg_is_challenge_hud.return_value = True
    stream = iter(zip(frames, states))

    def loop(**kw):
        for frame, state in stream:
            ui.device.image = frame
            ui.state = state
            yield

    ui.loop = loop
    monkeypatch.setattr(bowling, '_rear_view', lambda image: True)
    monkeypatch.setattr(bowling, 'read_rolls', lambda image, total: ui.state)
    return ui


def test_first_roll_turns_once_from_the_kept_yaw(monkeypatch):
    ui = _rear(monkeypatch, [_frame(50)] * 2 + [_frame(90)] * 2, [(0, 3)] * 4)
    knocked, yaw, scene = plan.aim_planned(ui, 10., 30., 6, 3, 0)
    assert (knocked, yaw) == (0, 30.)
    ui.joystick.camera_turn.assert_called_once_with(pytest.approx(20. / plan.REAR_GAIN))
    assert scene is not None


def test_an_aligned_view_rolls_without_a_drag(monkeypatch):
    ui = _rear(monkeypatch, [_frame(50)] * 2, [(0, 3)] * 2)
    assert plan.aim_planned(ui, 30., 30.5, 6, 3, 0)[:2] == (0, 30.)
    ui.joystick.camera_turn.assert_not_called()


def test_later_rolls_wait_for_the_view_of_the_last_roll(monkeypatch):
    # 20095 22:36: still frames of the armadillo stopped on the plaza (28 apart from the roll view) came
    # before the view returned to the yaw of the roll. Only that view may be turned from.
    reference = plan._scene(_frame(80))
    frames = [_frame(140)] * 3 + [_frame(84)] * 2 + [_frame(30)] * 2
    ui = _rear(monkeypatch, frames, [(3, 2)] * 7)
    knocked, yaw, _ = plan.aim_planned(ui, 30., 10., 6, 2, 3, reference)
    assert (knocked, yaw) == (3, 10.)
    ui.joystick.camera_turn.assert_called_once_with(pytest.approx(-20. / plan.REAR_GAIN))


def test_a_moving_view_or_another_turn_never_starts_a_drag(monkeypatch):
    frames = [_frame(v) for v in (10, 40, 70, 100, 130)]
    ui = _rear(monkeypatch, frames, [(0, 3)] * 5)
    assert plan.aim_planned(ui, 10., 30., 6, 3, 0) is None
    ui = _rear(monkeypatch, [_frame(50)] * 4, [(0, 2)] * 4)
    assert plan.aim_planned(ui, 10., 30., 6, 3, 0) is None
    ui.joystick.camera_turn.assert_not_called()


def test_a_large_turn_is_split_into_drags(monkeypatch):
    ui = _rear(monkeypatch, [_frame(50)] * 2 + [_frame(90)] * 2, [(0, 3)] * 4)
    plan.aim_planned(ui, 56., 205., 6, 3, 0)
    parts = [c.args[0] for c in ui.joystick.camera_turn.call_args_list]
    assert len(parts) == 2 and all(abs(p) <= 80. for p in parts)
    assert sum(parts) == pytest.approx(149. / plan.REAR_GAIN)


def test_planned_turns_roll_three_times_along_the_plan(monkeypatch):
    spec = minigame_spec(20203)
    lanes = plan.spec_plan(spec)
    ui = MagicMock()
    ui._bowling_yaw = 205.
    aims = iter([(0, lanes[0][0], 'a'), (3, lanes[1][0], 'b'), (5, lanes[0][0], 'c')])
    seen = []

    def aim(ui, yaw, lane, total, remaining, floor, reference):
        seen.append((round(yaw, 2), round(lane, 2), remaining, floor, reference))
        return next(aims)

    monkeypatch.setattr(plan, 'aim_planned', aim)
    monkeypatch.setattr(bowling, 'finish_bowling', lambda ui, spec, total, knocked: ('finish', knocked))
    assert bowling._planned_turns(ui, spec, 6, lanes) == ('finish', 5)
    first, second = lanes[0][0], lanes[1][0]
    assert seen == [(205., first, 3, 0, None), (first, second, 2, 0, 'a'), (second, first, 1, 3, 'b')]
    assert ui.device.touch.down.call_count == 3
