"""PL12081 returned across seed two at 1/14 after missing it to the east."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_descent
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_race import FlightReplay, _ui

# Independent local fixes from 01:19:53.38 to 01:20:02.08.
TRACE = (
    (.5, (294.84, -620.22)), (.87, (295.07, -615.90)), (.93, (296.08, -609.04)),
    (1.62, (297.59, -598.64)), (1.16, (297.07, -591.04)), (.81, (296.86, -583.83)),
    (.59, (294.81, -581.75)), (.72, (290.75, -585.88)), (.51, (289.94, -589.49)),
    (.76, (290.65, -595.09)), (.73, (293.48, -600.02)),
)


def _fix(point):
    return SimpleNamespace(position=point, plane=100000, local=True, camera=10., similarity=.95, inlier=.84)


@pytest.fixture
def slope(monkeypatch):
    monkeypatch.setattr(race_descent, 'game_lang', lambda: 'cn')
    ui = _ui()
    ui.is_mounted.side_effect = lambda: True
    ui.is_fly_up_visible.return_value = True
    course = race.Course.from_spec(minigame_spec(12081))
    return ui, course, race_descent.SecondDescent.for_course(course, took_off=False)


def test_12081_early_turn_preserves_the_first_crossing_and_slows_for_the_second(slope):
    ui, course, descent = slope
    old, near, first = (p for _, p in TRACE[:3])
    assert race.crossed(near, course.seeds[1][:2], course.seeds[0], radius=1.5, max_span=22.)
    aim, run = descent.steer(ui, _fix(near), old, .87, 0, 0, False, 8., True)
    assert not run and aim == pytest.approx(354.51, abs=.05)
    assert not descent.confirmed
    aim, run = descent.steer(ui, _fix(first), near, .93, 1, 1, False, 344.6, True)
    assert not run and 338. <= aim < 341. and descent.confirmed
    assert descent.steer(ui, _fix(TRACE[3][1]), first, 1.62, 1, 1, False, 306., True) == (306., False)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'changed', 'takeoff', 'down', 'up', 'mount', 'locked', 'plane', 'global', 'weak',
    'camera', 'no_hud', 'overlay', 'combat', 'score', 'later', 'no_previous', 'slow_frame', 'wrong_way',
])
def test_12081_only_steers_from_a_measured_airborne_start(slope, monkeypatch, bad):
    ui, course, _ = slope
    if bad == 'jp':
        monkeypatch.setattr(race_descent, 'game_lang', lambda: 'jp')
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10053))
    if bad == 'changed':
        course = replace(course, start=(294., -623., 200.))
    guide = race_descent.SecondDescent.for_course(course, took_off=bad == 'takeoff')
    if bad in ('jp', 'other', 'changed', 'takeoff'):
        assert guide is None
        return
    fix = _fix(TRACE[2][1])
    ui.is_flying.return_value = bad != 'down'
    ui.is_mounted.side_effect = lambda: bad != 'mount'
    ui.is_fly_up_visible.return_value = bad != 'up'
    ui.is_fly_up_locked.return_value = bad == 'locked'
    ui._mg_is_challenge_hud.return_value = bad != 'no_hud'
    ui.appear.return_value = bad == 'overlay'
    ui.is_field_combat.return_value = bad == 'combat'
    if bad == 'plane':
        fix.plane = 101000
    if bad == 'global':
        fix.local = False
    if bad == 'weak':
        fix.inlier = .3
    if bad == 'camera':
        fix.camera = None
    prev = None if bad == 'no_previous' else TRACE[3 if bad == 'wrong_way' else 1][1]
    score = 0 if bad == 'score' else 1
    assert guide.steer(ui, fix, prev, 1.7 if bad == 'slow_frame' else .93,
                       2 if bad == 'later' else 1, score, False, 33., True) == (33., True)
    assert not guide.confirmed


@pytest.mark.parametrize('bad', [
    'before_first', 'no_far_side', 'stale', 'score', 'single', 'long', 'wide', 'wrong_way', 'missing_up', None,
])
def test_12081_brakes_once_on_a_short_verified_return_at_one_of_fourteen(slope, bad):
    ui, _, guide = slope
    a, b = TRACE[-2][1], TRACE[-1][1]
    if bad != 'before_first':
        guide.steer(ui, _fix(TRACE[2][1]), TRACE[1][1], .93, 1, 1, False, 344., True)
    if bad != 'no_far_side':
        guide.steer(ui, _fix(TRACE[4][1]), TRACE[3][1], 1.16, 1, 1, False, 230., True)
    if bad == 'wrong_way':
        a, b = b, a
    if bad == 'wide':
        b = (290., -600.)
    if bad != 'stale':
        guide.steer(ui, _fix(a), TRACE[-3][1], .76, 1, 1, False, 97., True)
    ui.is_fly_up_visible.return_value = bad != 'missing_up'
    brake = guide.return_crossing(ui, _fix(b), a, 1.6 if bad == 'long' else .73,
                                  2 if bad == 'score' else 1, bad != 'single')
    assert brake is (bad is None)
    if brake:
        assert not guide.return_crossing(ui, _fix(b), a, .73, 1, True)
        aim, run = guide.steer(ui, _fix(b), None, .7, 1, 1, True, 62., True)
        assert not run and aim == pytest.approx(355.3, abs=.1)
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('late', [False, True])
def test_12081_measured_return_waits_for_the_actual_count_before_reentry(slope, clock, monkeypatch, late):
    ui, course, _ = slope
    stick = ui.joystick.__enter__.return_value
    point = TRACE[0][1]
    ended = []

    def frames(**kw):
        nonlocal point
        for i, (interval, point) in enumerate((*TRACE, *((.7, TRACE[-1][1]),) * 3)):
            clock.tick(interval)
            yield None
            ended.append((i, stick.release.call_count, stick.steer.call_count))

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = lambda *a, **k: _fix(point)
    monkeypatch.setattr(race, '_score', lambda *args: int(len(ended) >= 2) + int(late and len(ended) >= 11))
    assert not race._race(ui, course, Timer(course.limit).start())
    assert ended[10][1] == ended[9][1] + 1 and ended[10][2] == ended[9][2]
    assert ended[11][2] == ended[10][2] and ended[12][2] > ended[11][2]
    aimed = stick.steer.call_args_list[ended[12][2] - 1].args[0]
    assert aimed == pytest.approx(race.bearing(TRACE[-1][1], course.seeds[2 if late else 1]))
    ui.joystick.__exit__.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('frames', [(.4,), (.35, .45, .6, .35, .42, 1.1)])
def test_12081_controller_keeps_fourteen_real_pickups_and_does_not_take_off_again(slope, clock, monkeypatch, frames):
    replay = FlightReplay(clock, 12081, frames=frames)
    replay.ui.is_mounted = replay.ui.is_flying = replay.ui.is_fly_up_visible = lambda: True
    replay.ui.minimap.update = lambda *a, **k: _fix(replay.pos[:2])
    assert replay.run(monkeypatch)
    assert replay.visits == list(range(1, 15)) and replay.count == 14
    assert replay.closed and not replay.takeoffs
