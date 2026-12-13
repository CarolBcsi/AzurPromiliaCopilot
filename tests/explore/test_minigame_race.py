"""T02 race geometry, timed travel and challenge-state boundaries."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import DONE, FAILED


@pytest.fixture(autouse=True)
def _dialog_and_counter(monkeypatch):
    monkeypatch.setattr(race.OCR_MINIGAME_REWARD, 'ocr_single_line', lambda _: '奖励条件')
    monkeypatch.setattr(race.OCR_MINIGAME_START, 'ocr_single_line', lambda _: '开始')
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 13, 13))


def test_t02_all_courses_keep_asset_order_and_independent_time_limits():
    specs = minigame_specs(types=[2])
    assert len(specs) == 19
    for spec in specs:
        course = race.Course.from_spec(spec)
        assert course.seeds == tuple(spec.object_world_pos(o) for o in spec.objects_by_spawner(6040700))
        assert course.start == spec.object_world_pos(spec.objects_by_tag('start')[0])
        entrance = spec.objects_by_spawner(6040100, 6040110, 6040200, 6040210, 6040300, 6040310)
        assert course.entrance == spec.object_world_pos(entrance[0])
        assert course.gold == int(spec.parsed_params()['tier3'])
        assert course.gold <= course.limit
    course = race.Course.from_spec(minigame_spec(10053))
    assert course.kind == 0 and course.gold == 30 and course.limit == 50 and len(course.seeds) == 13
    # Ground course 10053 descends 16 m. A large delta from the entrance does not request flight.
    assert min(p[2] for p in course.seeds) < course.start[2] - 15
    assert race.Course.from_spec(minigame_spec(20039)).kind == 2
    assert race.Course.from_spec(minigame_spec(10117)).limit == 180
    assert race.Course.from_spec(minigame_spec(20017)).limit == 70


@pytest.mark.parametrize('raw,expected', [('018', 0), ('078', 0), ('218', 2), ('8／8', 8),
                                          ('978', None), ('0/18', None), ('2/9', None), ('Lv218', None)])
def test_short_courses_accept_only_their_actual_denominator(monkeypatch, raw, expected):
    ui = MagicMock()
    parsed = race.OCR_SEEDS.format_result(raw)
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: parsed)
    for pid in (10048, 12061):
        course = race.Course.from_spec(minigame_spec(pid))
        assert race._score(ui, len(course.seeds)) == expected


def test_t02_invalid_course_skips_without_input():
    spec = minigame_spec(10053)
    for version in (replace(spec, int_param='tier3#99|tier1#50'), replace(spec, int_param=''),
                    replace(spec, forbid_mount=True), replace(spec, objects=())):
        assert race.Course.from_spec(version) is None


def test_t02_interpolates_short_crossing_but_not_teleport_or_parallel_pass():
    seed = (0, 0, 200)
    assert race.crossed((-4, 0), (4, 0), seed)
    assert not race.crossed((-4, 3), (4, 3), seed)
    assert not race.crossed((-14, 0), (14, 0), seed)
    assert not race.crossed(None, (4, 0), seed)


def _ui():
    ui = MagicMock()
    ui.is_in_main.side_effect = lambda: not ui._mg_trigger_prompt.called or ui.device.click.called
    ui.appear.return_value = False
    ui.is_field_combat.return_value = False
    ui.match_white.return_value = False
    ui.loop.side_effect = lambda **kwargs: range(20)
    ui._mg_move_to.return_value = True
    ui._mg_trigger_prompt.return_value = '坐骑挑战'
    ui._mg_is_challenge_hud.return_value = True
    ui.handle_guide_card.return_value = False
    ui.mount_set.return_value = True
    ui.is_mounted.side_effect = lambda: ui.mount_set.called or ui.fly_takeoff.called
    ui._mg_claim_all_rewards.return_value = DONE
    ui.is_flying.return_value = True
    ui.is_fly_up_locked.return_value = False
    ui.flight_stamina.return_value = None
    return ui


@pytest.mark.parametrize('trigger', [None, 'overlay'])
def test_t02_no_entrance_never_walks_to_finish_chests(trigger):
    ui = _ui()
    ui._mg_trigger_prompt.return_value = trigger
    assert race.mount_race(ui, minigame_spec(10053)) == FAILED
    ui.mount_set.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_pl10039_long_preview_and_automatic_mount(monkeypatch, clock):
    spec = minigame_spec(10039)
    ui = _ui()
    remaining = [False] * 16 + [True, True]
    ui.is_in_main.side_effect = lambda: not ui._mg_trigger_prompt.called or remaining.pop(0)
    ui.is_mounted.side_effect = lambda: True
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 15, 15))

    def frames(timeout=None, **kw):
        if timeout:
            timeout.start()
        for _ in range(25):
            clock.tick(.8)
            if timeout and timeout.reached():
                break
            yield None

    ui.loop.side_effect = frames
    course = race.Course.from_spec(spec)
    assert race._start(ui, spec, course)
    ui.device.click.assert_called_once_with(race.MINIGAME_START_BUTTON)
    ui.is_in_main.side_effect = None
    ui.is_in_main.return_value = True
    ui._mg_is_challenge_hud.return_value = False
    assert not race._race(ui, course, Timer(course.limit).start())
    ui.mount_set.assert_not_called()
    ui.fly_takeoff.assert_not_called()


def test_t02_mismatched_course_total_is_not_a_valid_start():
    ui = _ui()
    assert not race._start(ui, minigame_spec(10039), race.Course.from_spec(minigame_spec(10039)))
    ui.mount_set.assert_not_called()


def test_t02_unconfirmed_hud_or_mount_failure_never_counts():
    for hud, mount in ((False, True), (True, False)):
        ui = _ui()
        ui._mg_is_challenge_hud.return_value = hud
        ui.mount_set.return_value = mount
        assert race.mount_race(ui, minigame_spec(10053)) == FAILED
        ui._mg_claim_all_rewards.assert_not_called()
        ui.minimap.update.assert_not_called()


def test_t02_start_pill_without_race_header_is_not_a_valid_drawer(monkeypatch):
    ui = _ui()
    ui.is_in_main.side_effect = [True] + [False] * 50
    monkeypatch.setattr(race.OCR_MINIGAME_REWARD, 'ocr_single_line', lambda _: '')
    monkeypatch.setattr(race.OCR_MINIGAME_START, 'ocr_single_line', lambda _: '开始')
    assert race.mount_race(ui, minigame_spec(10053)) == FAILED
    ui.device.click.assert_not_called()


def _fix(x, z):
    return SimpleNamespace(position=(x, z), camera=3, local=True, similarity=.93, inlier=.8)


def _finish_counter(monkeypatch, ui, course, frame):
    """Motion-only traces end on the final pickup with the HUD still visible.

    Earlier frames carry no counter evidence. Keep these tests about steering
    and provide the otherwise missing last read instead of accepting an empty HUD.
    """
    total = len(course.seeds)
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (
        (total, 0, total) if ui.minimap.update.call_count == frame else (0, 0, 0)))


def test_t02_mid_race_hud_loss_or_localization_failure_releases_stick():
    for fail_hud in (True, False):
        ui = _ui()
        ui._mg_is_challenge_hud.side_effect = [True] * 3 + [not fail_hud] * 20
        ui.minimap.update.side_effect = [_fix(220, -395)] + [SimpleNamespace(position=None)] * 20
        assert race.mount_race(ui, minigame_spec(10053)) == FAILED
        ui.joystick.__exit__.assert_called_once()
        ui.device.screenshot_interval_set.assert_called_with()
        ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('at_finish', [True, False])
def test_t02_disappearing_hud_requires_measured_final_seed(at_finish):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 0), (0, 16, 0)), 0, 30, 50)
    ui._mg_is_challenge_hud.side_effect = [True, False]
    ui.minimap.update.side_effect = [_fix(0, 8), _fix(0, 16 if at_finish else 12)]
    assert race._race(ui, course, Timer(50).start()) is at_finish


def test_t02_flying_seeds_use_vertical_controls_without_repeated_mounting(clock, monkeypatch):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 4), (0, 16, -2.5)), 1, 30, 50)
    ui.minimap.update.side_effect = [_fix(0, 0), _fix(0, 8), _fix(0, 16)]
    _finish_counter(monkeypatch, ui, course, 3)

    def frames(**kwargs):
        for _ in range(3):
            clock.tick(1)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(50).start())
    ui.fly_takeoff.assert_called_once()
    ui.mount_set.assert_not_called()
    stick = ui.joystick.__enter__.return_value
    stick.fly_up_hold.assert_called_once()
    stick.fly_down_hold.assert_called_once()
    ui.joystick.__exit__.assert_called_once()


def test_t02_timeout_cannot_open_rewards(clock):
    ui = _ui()
    ui.mount_set.side_effect = lambda _: clock.tick(51) or True
    assert race.mount_race(ui, minigame_spec(10053)) == FAILED
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_partial_finish_cannot_claim_gold(monkeypatch, clock):
    ui = _ui()
    ui._mg_is_challenge_hud.side_effect = [True, True, False, False]
    monkeypatch.setattr(race, '_race', lambda *args: clock.tick(36) or True)
    assert race.mount_race(ui, minigame_spec(10053)) == FAILED
    ui._mg_claim_all_rewards.assert_called_once()


@pytest.mark.parametrize('safe, dashes', [(False, 0), (True, 1)])
def test_t02_straight_sprint_only_with_navigation_clearance(safe, dashes, clock, monkeypatch):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 40, 0),), 0, 30, 50)
    ui.minimap.update.side_effect = [_fix(0, 0), _fix(0, 4), _fix(0, 8), _fix(0, 40)]
    _finish_counter(monkeypatch, ui, course, 4)
    ui._nav_mount_dash_due.return_value = safe

    def frames(**kw):
        for _ in range(4):
            clock.tick(.5)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(50).start())
    assert ui.joystick.__enter__.return_value.dash.call_count == dashes


@pytest.mark.parametrize('bad', ['single', 'wrong_total', 'nonlocal', 'late', 'implausible', None])
def test_t02_pl10048_glide_through_two_before_the_next_localization(monkeypatch, clock, bad):
    course = race.Course.from_spec(minigame_spec(10048))
    # 15:45:57 to 15:46:00: frame 15 was 0/8, frames 16 and 17
    # were 2/8, already 9.13m and 14.89m from the first orb.
    points = [(-507.63, -91.64), (-515.41, -102.04), (-517.87, -107.64), (-517.76, -115.34)]
    if bad == 'implausible':
        points[1:3] = [(-532., -101.), (-532., -101.)]
    ui = _ui()
    seen = []
    stick = ui.joystick.__enter__.return_value
    stick.steer.side_effect = lambda angle, **kw: seen.append((ui.step, angle))
    reads = [0, 2, 1 if bad == 'single' else 2, 0]

    def frames(**kw):
        for ui.step, p in enumerate(points):
            clock.tick(2.2 if bad == 'late' and ui.step == 2 else .8)
            fix = _fix(*p)
            if ui.step == 2 and bad == 'nonlocal':
                fix.local = False
            ui.minimap.update.return_value = fix
            yield

    def score(image):
        n = reads[ui.step]
        return n, 8 - n, 18 if bad == 'wrong_total' else 8

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    assert not race._race(ui, course, Timer(90).start())
    # Only the verified pair permits turning west to the third orb.
    west = [angle for step, angle in seen if step == 3 and 265 < angle < 340]
    assert bool(west) == (bad is None)
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_double_counter_cannot_stand_in_for_finish_or_long_leg():
    course = race.Course.from_spec(minigame_spec(10048))
    assert not race._close_pair(course, len(course.seeds) - 2, course.seeds[-1][:2])
    assert not race._close_pair(course, 1, course.seeds[2][:2])
    assert not race._close_pair(course, 0, course.seeds[4][:2])


@pytest.mark.parametrize('bad', ['water', 'gate', 'clear', 'missing', 'wrong_layer', 'unknown_plane', None])
def test_t02_pl10039_side_step_requires_both_legs_on_dry_reachable_terrain(bad):
    from tasks.map.route.walk import load_walk

    ui = _ui()
    ui.minimap.plane = 100000 if bad != 'unknown_plane' else None
    walk = load_walk(100000)
    ui.nav_walk.return_value = None if bad == 'missing' else walk
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    course = race.Course.from_spec(minigame_spec(10039))
    origin = (-400.84, -439.13)
    seed = course.seeds[1]
    assert walk.line(origin, seed[:2]).blocked == pytest.approx(2.93, abs=.01)
    if bad == 'clear':
        origin = (-396., -434.4)
    if bad == 'water':
        origin = (-517.75, -115.36)
        seed = race.Course.from_spec(minigame_spec(10048)).seeds[2]
    if bad == 'wrong_layer':
        seed = (*seed[:2], seed[2] + 5.)
    point = race._ground_flank(ui, origin, seed)
    if bad:
        assert point is None
        return
    assert point == pytest.approx((-397.756, -440.785), abs=.01)
    assert math.dist(origin, point) == pytest.approx(3.5)
    for a, b in [(origin, point), (point, seed[:2])]:
        line = walk.line(a, b)
        assert not line.is_blocked and not line.water and not line.steep
    assert ui.nav_flight_clear_of_gates.call_count >= 2


def test_t02_pl10039_stalled_tree_can_only_prompt_one_side_step_per_seed(monkeypatch, clock):
    from tasks.map.route.walk import load_walk

    course = race.Course.from_spec(minigame_spec(10039))
    ui = _ui()
    ui.minimap.plane = 100000
    ui.nav_walk.return_value = load_walk(100000)
    ui.nav_flight_clear_of_gates.return_value = True
    positions = [(-401.59, -449.67)] + [(-400.84, -439.13)] * 26

    def frames(**kw):
        for p in positions:
            clock.tick(.8)
            ui.minimap.update.return_value = _fix(*p)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (1, 14, 15))
    pulses = []
    monkeypatch.setattr('tasks.map.control.joystick.walk_pulse', lambda *args: pulses.append(args))
    assert not race._race(ui, course, Timer(90).start())
    assert len(pulses) == 1
    assert 115 < pulses[0][1] < 122 and pulses[0][2] == 350
    ui._mg_claim_all_rewards.assert_not_called()
    ui.joystick.__exit__.assert_called_once()


@pytest.mark.parametrize('next_frame', ['fresh', 'gate', 'stale', 'global', 'score', 'moved', 'jp'])
def test_t02_pl10039_slow_ocr_must_recheck_the_tree_before_a_side_step(monkeypatch, clock, next_frame):
    from tasks.map.route.walk import load_walk

    ui = _ui()
    ui.minimap.plane = 100000
    ui.nav_walk.side_effect = load_walk
    ui.is_flying.return_value = False
    ui.nav_flight_clear_of_gates.side_effect = lambda *a: not (next_frame == 'gate' and ui.step >= 6)
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if next_frame == 'jp' else 'cn')
    course = race.Course.from_spec(minigame_spec(10039))
    # 15:47:32–38, seed two. The first stationary counter read took
    # .937s from capture. The mount is still behind 2.94m of tree trunk.
    points = [(-402.83, -457.24), (-401.58, -449.67), (-400.32, -439.08), (-400.8, -439.17),
              (-400.79, -439.18), (-400.8, -439.18)]
    points.extend([(-400.84, -439.13)] * 5)
    intervals = (.81, 1.47, 1.91, 1.35, 1.07, .77, .64, .69, .64, .68, 1.03)
    slow = []
    seen = []
    pulses = []

    def frames(**kw):
        for ui.step, point in enumerate(points):
            clock.tick(intervals[ui.step])
            if ui.step >= 6 and next_frame == 'moved':
                point = (-396., -434.4)
            fix = _fix(*point)
            fix.local = not (ui.step >= 6 and next_frame == 'global')
            ui.minimap.update.return_value = fix
            yield

    def score(image):
        seen.append(ui.step)
        if ui.step == 5 or (ui.step > 5 and next_frame == 'stale'):
            clock.tick(.937)
            slow.append(ui.step)
        count = 2 if next_frame == 'score' and ui.step >= 6 else int(ui.step > 0)
        return count, 15 - count, 15

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    monkeypatch.setattr('tasks.map.control.joystick.walk_pulse', lambda *args: pulses.append((ui.step, args)))
    assert not race._race(ui, course, Timer(90).start())
    assert slow and slow[0] == 5
    assert len(pulses) == int(next_frame == 'fresh')
    if pulses:
        step, (_, heading, duration) = pulses[0]
        assert step == 6 and step in seen
        assert 115 < heading < 122 and duration == 350
    ui._mg_claim_all_rewards.assert_not_called()
    ui.joystick.__exit__.assert_called_once()


def test_t02_pl10039_rechecks_missed_seed_from_the_counter(monkeypatch, clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 0), (0, 25, 0)), 0, 30, 50)
    # The minimap crossed the first seed but the two-frame count remained zero for more
    # than the HUD update allowance. The controller must turn around before reaching seed 2.
    ui.minimap.update.side_effect = [_fix(0, z) for z in (8, 12, 14, 16)]
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 2, 2))

    def frames(**kw):
        for _ in range(4):
            clock.tick(.8)
            yield None

    ui.loop.side_effect = frames
    assert not race._race(ui, course, Timer(50).start())
    assert ui.joystick.__enter__.return_value.steer.call_args.args[0] == 180
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_pl10039_brakes_at_missed_fourth_seed_and_reacquires_from_rest(clock, monkeypatch):
    ui = _ui()
    actual = race.Course.from_spec(minigame_spec(10039))
    seed = actual.seeds[3]
    course = replace(actual, seeds=(seed,))
    # Trace the missed fourth seed from the water side. The first moving fix after
    # braking is still drifting. Re-steer only when both following fixes agree.
    coords = [
        (-391.55, -416.96), (-390.7, -404.1), (-388.7, -396.0), (-387.0, -389.7),
        (-386.6, -388.9), (-386.55, -388.9), seed[:2],
    ]
    ui.minimap.update.side_effect = [_fix(*point) for point in coords]
    _finish_counter(monkeypatch, ui, course, len(coords))
    log = []
    stick = ui.joystick.__enter__.return_value
    stick.steer.side_effect = lambda angle, **kw: log.append((clock.now, angle))
    stick.release.side_effect = lambda: log.append((clock.now, 'brake'))

    def frames(**kw):
        for _ in coords:
            clock.tick(.8)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(50).start())
    assert [action for _, action in log].count('brake') == 1
    assert log[-2][1] == 'brake'
    assert log[-1][0] - log[-2][0] == pytest.approx(2.4)
    assert log[-1][1] == pytest.approx(180, abs=3)
    stick.dash.assert_not_called()


def test_t02_pl10039_short_straights_need_no_extra_dash(clock, monkeypatch):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 25, 0),), 0, 60, 120)
    ui.minimap.update.side_effect = [_fix(0, z) for z in (0, 5, 12, 20, 25)]
    _finish_counter(monkeypatch, ui, course, 5)
    ui._nav_mount_dash_due.return_value = True

    def frames(**kw):
        for _ in range(5):
            clock.tick(.5)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(120).start())
    ui.joystick.__enter__.return_value.dash.assert_not_called()


def test_t02_stops_a_close_orbit_instead_of_chasing_around_the_seed(clock, monkeypatch):
    ui = _ui()
    course = race.Course((5, 0, 0), (5, 0, 0), ((0, 0, 0),), 0, 60, 120)
    # A perfect half circle keeps the distance constant. The overshoot heuristic alone
    # will not catch this case. The mount controller identifies the orbit at 180 degrees.
    positions = [(5, 0), (0, 5), (-5, 0), (-5.1, 0), (0, 0)]
    ui.minimap.update.side_effect = [_fix(*p) for p in positions]
    _finish_counter(monkeypatch, ui, course, len(positions))

    def frames(**kw):
        for _ in positions:
            clock.tick(.5)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(120).start())
    ui.joystick.__enter__.return_value.release.assert_called_once()


def test_t02_boost_past_counter_window_rechecks_after_stall(monkeypatch, clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 9, 0), (0, 44, 0)), 0, 60, 120)
    # A boost covers more than the maximum trusted interpolation gap in one frame.
    # No 6m proximity sample and no orbit. The HUD is the only evidence of pickup.
    fixes = [0, 29, 32, 33, 33, 33, 33, 33, 33, 44]
    ui.minimap.update.side_effect = [_fix(0, z) for z in fixes]
    samples = []

    def score(image):
        samples.append(clock.now)
        return (2, 0, 2) if ui.minimap.update.call_count == len(fixes) else (1, 1, 2)

    def frames(**kw):
        for _ in fixes:
            clock.tick(.8)
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    assert race._race(ui, course, Timer(120).start())
    assert len(samples) >= 2
    ui.joystick.__enter__.return_value.release.assert_called()


def test_t02_pl20039_only_anticipates_real_boosts_in_a_short_water_turn():
    course = race.Course.from_spec(minigame_spec(20039))
    assert course.boosts == frozenset({1, 2, 4, 6, 8})
    assert [i+1 for i in range(len(course.seeds)) if race._tight_bend(course, i)] == [2, 3, 7, 9]
    assert not race._tight_bend(replace(course, boosts=frozenset()), 1)
    assert not race._tight_bend(replace(course, kind=1), 1)
    assert race._coasting_to_seed((640.87, 546.78), (636.22, 542.81), course.seeds[1], .633)


def test_t02_short_ground_bends_only():
    actual = race.Course.from_spec(minigame_spec(10039))
    assert [i + 1 for i in range(len(actual.seeds)) if race._tight_bend(actual, i)] == [5, 10, 11]
    assert not race._tight_bend(replace(actual, kind=1), 4)
    assert not race._tight_bend(replace(actual, kind=2), 4)
    easy = race.Course.from_spec(minigame_spec(20040))
    assert not any(race._tight_bend(easy, i) for i in range(len(easy.seeds)))
    assert race._tight_bend(race.Course.from_spec(minigame_spec(10048)), 3)


@pytest.mark.parametrize('before, here, dt, brake', [
    ((0, -9), (0, -4), .5, True),
    ((0, -9), (0, -4), 1.2, False),    # approaching slowly
    ((0, -9), (0, -4), .1, False),     # implausible jump
    ((0, -9), (0, -4), 1.4, False),    # stale frame
    ((0, -1), (0, -5), .4, False),     # moving away
    ((3, -9), (3, -4), .5, False),     # parallel miss
    (None, (0, -4), .5, False),
])
def test_t02_prebrake_requires_a_plausible_crossing(before, here, dt, brake):
    assert race._coasting_to_seed(before, here, (0, 0, 10), dt) is brake


def test_t02_pl10039_brake_before_ocr_and_wait_for_drift_after_fifth_seed(monkeypatch, clock):
    # Recreate the 49° turn out of the boost at seed 5 using the surveyed course.
    # The HUD increments while the mount is still moving north past the turn.
    actual = race.Course.from_spec(minigame_spec(10039))
    fourth, fifth, sixth = actual.seeds[3:6]
    course = replace(actual, start=fourth, seeds=(fifth, sixth))

    def approach(ratio):
        return tuple(a + (b - a) * ratio for a, b in zip(fourth[:2], fifth[:2]))

    positions = [approach(r) for r in (0., .41, .76, 1., 1.15, 1.16)] + [sixth[:2]]
    ui = _ui()
    stick = ui.joystick.__enter__.return_value
    events = []
    stick.release.side_effect = lambda: events.append((ui.step, 'release'))
    stick.steer.side_effect = lambda *a, **k: events.append((ui.step, 'steer'))
    ui.minimap.update.side_effect = [_fix(*p) for p in positions]

    def score(image):
        events.append((ui.step, 'ocr'))
        count = int(ui.step >= 3) + int(ui.step == len(positions) - 1)
        return count, 2 - count, 2

    def frames(**kw):
        for ui.step in range(len(positions)):
            clock.tick(.55)
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    assert race._race(ui, course, Timer(50).start())
    assert events.index((2, 'release')) < events.index((2, 'ocr'))
    assert [step for step, action in events if action == 'steer'] == [0, 1, 5]
    assert stick.release.call_count == 1
    stick.dash.assert_not_called()


@pytest.mark.parametrize('open_on_arrival', [False, True])
def test_t02_pl10048_drawer_open_before_prompt_needs_all_medals(monkeypatch, open_on_arrival):
    spec = minigame_spec(10048)
    ui = _ui()
    ui.is_in_main.side_effect = lambda: ui.device.click.called or (
        not open_on_arrival and not ui._mg_trigger_prompt.called)
    ui._mg_trigger_prompt.return_value = 'overlay'
    ui.appear.side_effect = lambda button: button in (race.MG_DRAWER_GOLD, race.MG_DRAWER_SILVER, race.MG_DRAWER_START)
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (1, 7, 8))
    assert race._start(ui, spec, race.Course.from_spec(spec))
    ui.camera_set.assert_not_called()
    ui.device.click.assert_called_once_with(race.MG_DRAWER_START)
    assert ui._mg_trigger_prompt.call_count == int(not open_on_arrival)


@pytest.mark.parametrize('pl', [10077, 12061])
@pytest.mark.parametrize('bad', ['start', 'gold', 'silver', 'offset', 'other_course', None])
def test_t02_flight_drawer_instructions_shift_both_medals_but_not_start(pl, bad):
    import numpy as np

    ui = _ui()
    frame = np.zeros((720, 1280, 3), np.uint8)
    ui.device.image = frame
    ui.appear.side_effect = lambda button: button == race.MG_DRAWER_START and bad != 'start'
    course = race.Course.from_spec(minigame_spec(pl if bad != 'other_course' else 10039))
    for label, icon in [('gold', race.MG_DRAWER_GOLD), ('silver', race.MG_DRAWER_SILVER)]:
        if bad == label:
            continue
        template = race.get_button(icon).templates[0]
        x, y, right, bottom = template.area
        offset = 155 if bad == 'offset' and label == 'silver' else 124
        frame[y+offset:bottom+offset, x:right] = template.image
    assert race._drawer(ui, course) is (bad is None)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['lost', 'global', 'far', 'plane', 'wrong_score', 'late', None])
def test_t02_pl10077_first_orb_during_countdown_requires_two_local_fixes(monkeypatch, bad):
    ui = _ui()
    spec = minigame_spec(10077)
    course = race.Course.from_spec(spec)
    frames = [_fix(194.54, -246.89), _fix(195.28, -249.05)]
    for fix in frames:
        fix.plane = spec.plane
    if bad == 'lost':
        frames[0].position = None
    elif bad == 'global':
        frames[0].local = False
    elif bad == 'far':
        frames[0].position = course.start[:2]
    elif bad == 'plane':
        frames[0].plane = 101000
    elif bad == 'late':
        frames[0].inlier = .2
    ui.minimap.update.side_effect = frames
    ui.loop.side_effect = lambda **kwargs: range(3)
    score = 2 if bad == 'wrong_score' else 1
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (score, 13 - score, 13))
    assert race._start(ui, spec, course) is (bad is None)
    assert ui.minimap.set_plane.call_count == int(score == 1)
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_pl12061_seed_hud_restores_takeoff_prior_once(monkeypatch):
    ui = _ui()
    spec = minigame_spec(12061)
    course = race.Course.from_spec(spec)
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 8, 8))
    assert race._start(ui, spec, course)
    ui.minimap.set_plane.assert_called_once_with(spec.plane, position=course.start[:2], radius=40.)
    ui.minimap.update.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    'absent', 'wrong', 'one_frame', 'moving', 'far', 'global', 'plane', 'combat', 'popup', 'active', 'mounted', None,
])
def test_t02_pl12061_stalled_short_walk_still_requires_two_nearby_ride_prompts(monkeypatch, bad):
    from tasks.explore.minigames import runner

    ui = _ui()
    spec = minigame_spec(12061)
    course = race.Course.from_spec(spec)
    ui._mg_trigger_prompt.return_value = None
    ui._mg_move_to.side_effect = [True, False]
    ui.loop.side_effect = lambda **kwargs: range(2 if not ui.device.click.called else 3)
    ui.is_in_main.side_effect = lambda: ui.device.click.call_count != 1
    ui.is_flying.return_value = False
    ui.is_mounted.side_effect = lambda: bad == 'mounted'
    ui._mg_is_challenge_hud.side_effect = lambda: (
        ui.device.click.call_count == 2 or (bad == 'active' and ui.minimap.update.called))
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.minimap.update.called
    ui.appear.side_effect = lambda a: a == race.POPUP_CONFIRM and bad == 'popup' and ui.minimap.update.called
    checks = [_fix(-400.24, 347.41), _fix(-400.23, 347.40)]
    for fix in checks:
        fix.plane = spec.plane
    if bad == 'moving':
        checks[1].position = (-399.83, 347.41)
    if bad == 'global':
        checks[1].local = False
    if bad == 'plane':
        checks[1].plane = 101000
    if bad == 'far':
        checks[1].position = (-400.91, 347.34)
    ui.minimap.update.side_effect = checks
    rows = [('坐骑挑战', 'row1'), ('坐骑挑战', 'row2')]
    if bad == 'wrong':
        rows = [('开始挑战', 'row1')] * 2
    if bad == 'absent':
        rows = [None, None]
    if bad == 'one_frame':
        rows[0] = None
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: rows.pop(0))
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 8, 8))
    assert race._start(ui, spec, course) is (bad is None)
    assert [c.args[0] for c in ui.device.click.call_args_list] == (
        ['row2', race.MINIGAME_START_BUTTON] if bad is None else [])
    ui.camera_set.assert_not_called()
    ui._mg_face_nearby.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_never_clicks_unidentified_overlay_or_partial_drawer():
    spec = minigame_spec(10048)
    for missing in (race.MG_DRAWER_GOLD, race.MG_DRAWER_SILVER, race.MG_DRAWER_START):
        ui = _ui()
        ui.is_in_main.side_effect = lambda: False
        ui.appear.side_effect = lambda button: button != missing
        assert not race._start(ui, spec, race.Course.from_spec(spec))
        ui.device.click.assert_not_called()


def test_t02_distant_first_seed_does_not_allow_a_nonzero_start(monkeypatch):
    spec = minigame_spec(20040)
    ui = _ui()
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (1, 14, 15))
    assert not race._start(ui, spec, race.Course.from_spec(spec))


def test_t02_pl10039_steers_through_confirmed_boost_without_waiting_for_a_stop(monkeypatch, clock):
    actual = race.Course.from_spec(minigame_spec(10039))
    fourth, fifth, sixth = actual.seeds[3:6]
    course = replace(actual, start=fourth, seeds=(fifth, sixth))
    # 09:13:19–23. The fifth seed registered, but after releasing the joystick
    # the mount was moving at ~13 m/s, 36 m off before the old timeout.
    positions = [fourth[:2], (-385., -397.), (-382.78, -386.84), (-380.9, -382.9),
                 (-378.75, -378.25), (-375., -383.), sixth[:2]]
    ui = _ui()
    ui.minimap.update.side_effect = [_fix(*p) for p in positions]
    stick = ui.joystick.__enter__.return_value
    events = []
    stick.steer.side_effect = lambda angle, **kw: events.append((ui.step, angle))
    stick.release.side_effect = lambda: events.append((ui.step, 'release'))

    def frames(**kw):
        for ui.step in range(len(positions)):
            clock.tick(.5)
            yield None

    ui.loop.side_effect = frames
    def score(_):
        count = int(ui.step >= 2) + int(ui.step == len(positions) - 1)
        return count, 2 - count, 2

    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    assert race._race(ui, course, Timer(50).start())
    assert (2, 'release') in events
    assert any(step == 3 and 90. < angle < 130. for step, angle in events if angle != 'release')


def test_t02_pl20040_brakes_on_a_missed_location_before_chasing_the_next(monkeypatch, clock):
    actual = race.Course.from_spec(minigame_spec(20040))
    second, third, fourth = actual.seeds[1:4]
    course = replace(actual, start=second, seeds=(third, fourth))
    ui = _ui()
    positions = [second[:2], (619., 875.), (619., 883.7), (618.8, 888.), (618.8, 888.),
                 (618.8, 888.), (618.8, 888.), (618.8, 888.)]
    ui.minimap.update.side_effect = [_fix(*p) for p in positions]
    stick = ui.joystick.__enter__.return_value
    brakes, steering = [], []
    stick.steer.side_effect = lambda angle, **kw: steering.append((ui.step, angle))
    stick.release.side_effect = lambda: brakes.append(ui.step)

    def frames(**kw):
        for ui.step in range(len(positions)):
            clock.tick(.6)
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 2, 2))
    assert not race._race(ui, course, Timer(50).start())
    assert brakes == [2]
    assert 135. < steering[-1][1] < 180.
    ui._mg_claim_all_rewards.assert_not_called()


def test_t02_intercept_limits_cross_track_corrections_and_rejects_jumps():
    direct = race.bearing((0., 0.), (0., 10.))
    assert race._intercept((0., -5.), (0., 0.), (0., 10.), .45) == direct
    assert race._intercept((-22., 0.), (0., 0.), (0., 10.), .4) == direct
    assert race._intercept((-5., 0.), (0., 0.), (0., 10.), 1.6) == direct
    assert 340. <= race._intercept((-5., 0.), (0., 0.), (0., 10.), .4) < 360.


@pytest.mark.parametrize('raw, expected', [
    ('2715', 2), ('2115', 2), ('2／15', 2), ('2/15', 2), ('12715', 12),
    ('1715', 1), ('2716', None), ('16715', None), ('2--15-', None), ('Lv2715', None),
])
def test_t02_pl20040_narrow_slash_only_before_the_course_total(monkeypatch, raw, expected):
    ui = _ui()
    parsed = race.OCR_SEEDS.format_result(raw)
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: parsed)
    assert race._score(ui, 15) == expected


def test_t02_no_stale_counter_brake_on_interpolated_crossing(monkeypatch, clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 0), (0, 27, 0)), 0, 30, 50)
    ui.minimap.update.side_effect = [_fix(0, z) for z in (4., 15., 20., 27.)]
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line',
                        lambda _: (2, 0, 2) if ui.minimap.update.call_count == 4 else (0, 2, 2))

    def frames(**kw):
        for _ in range(4):
            clock.tick(.55)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(50).start())
    ui.joystick.__enter__.return_value.release.assert_not_called()


@pytest.mark.parametrize('bad', ['combat', 'overlay', 'wrong_row'])
def test_t02_pl10039_second_approach_only_from_a_quiet_world(bad):
    spec = minigame_spec(10039)
    ui = _ui()
    ui.is_in_main.side_effect = lambda: True
    ui._mg_trigger_prompt.side_effect = [None, None]
    ui.is_field_combat.return_value = bad == 'combat'
    ui._mg_is_challenge_hud.return_value = bad == 'overlay'
    assert not race._start(ui, spec, race.Course.from_spec(spec))
    assert ui._mg_move_to.call_count == (2 if bad == 'wrong_row' else 1)
    assert ui._mg_trigger_prompt.call_count == ui._mg_move_to.call_count
    ui.device.click.assert_not_called()
    ui.camera_set.assert_not_called()


AIR_COURSES = [s.id for s in minigame_specs(types=[2]) if race.Course.from_spec(s).kind == 1]


class FlightReplay:
    """Simulated inputs into real courses. Only this model can see the mount's actual altitude."""

    def __init__(self, clock, pl, *, frames=(.4,), lift=1.5, reject=None, permanent=False, speed=11.5, lag=.1):
        self.course = race.Course.from_spec(minigame_spec(pl))
        self.clock, self.frames, self.lift, self.speed, self.lag = clock, frames, lift, speed, lag
        self.pos = self.course.start
        self.reject, self.permanent = reject, permanent
        self.visits = []
        self.frame = self.count = self.takeoffs = 0
        self.inside = self.closed = False
        self.motion = (0., 0.)
        self.vertical = 0.
        self.applied = self.motion, self.vertical
        self.ui = SimpleNamespace(
            joystick=self, GOTO_SCREENSHOT_INTERVAL=.1, nav_fly_has_stamina=False,
            device=SimpleNamespace(image=None, screenshot_interval_set=lambda *a: None,
                                   stuck_record_clear=lambda: None),
            minimap=SimpleNamespace(update=lambda *a, **k: _fix(*self.pos[:2])),
            _nav_sync_speed_max=lambda *a: None, is_mounted=lambda: False, is_flying=lambda: bool(self.takeoffs),
            fly_takeoff=self.takeoff, is_fly_up_locked=lambda: False, flight_stamina=lambda: None,
            is_in_main=lambda: True, is_field_combat=lambda: False, appear=lambda *a: False,
            match_white=lambda *a, **k: False, _mg_is_challenge_hud=lambda: self.count < len(self.course.seeds),
            loop=self.loop,
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
        self.fly_vertical_release()
        self.closed = True

    def takeoff(self, climb_s, heading):
        self.takeoffs += 1
        self.pos = (*self.pos[:2], self.pos[2] + self.lift + climb_s * 4.)
        self.clock.tick(.8 + climb_s)
        return True

    def steer(self, angle, run=False):
        speed = self.speed if run else 3.5
        self.motion = speed * math.sin(math.radians(angle)), speed * math.cos(math.radians(angle))

    def release(self):
        self.motion = (0., 0.)

    def fly_up_hold(self):
        self.vertical = 4.

    def fly_down_hold(self):
        self.vertical = -6.5

    def fly_vertical_release(self):
        self.vertical = 0.

    def action_keepalive(self):
        pass

    def _move(self, dt, motion, vertical):
        # Sample the 3D sphere at 50 Hz independently of screenshots and
        # controller-side segment interpolation. A rejected pickup needs an exit.
        steps = max(1, math.ceil(dt * 50))
        dx, dz, dy = (v * dt / steps for v in (*motion, vertical))
        for _ in range(steps):
            x, z, y = self.pos
            self.pos = x + dx, z + dz, y + dy
            if self.count >= len(self.course.seeds):
                break
            if math.dist(self.pos, self.course.seeds[self.count]) > 2.4:
                self.inside = False
            elif not self.inside:
                self.inside = True
                self.visits.append(self.count + 1)
                if self.count + 1 == self.reject and (self.permanent or self.visits.count(self.reject) == 1):
                    continue
                self.count += 1
                self.inside = False

    def loop(self, **kw):
        while self.frame < 1200:
            dt = self.frames[self.frame % len(self.frames)]
            self._move(self.lag, *self.applied)
            self._move(dt - self.lag, self.motion, self.vertical)
            self.applied = self.motion, self.vertical
            self.clock.tick(dt)
            self.frame += 1
            yield None

    def run(self, monkeypatch):
        total = len(self.course.seeds)
        monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (self.count, total - self.count, total))
        return race._race(self.ui, self.course, Timer(self.course.limit).start())


@pytest.mark.parametrize('pl', AIR_COURSES)
@pytest.mark.parametrize('lift,frames', [
    (1.5, (.4,)), (0., (.35, .45, .6, .35, .42, 1.1)), (3., (.35, .45, .6, .35, .42, 1.1)),
])
def test_t02_air_courses_require_independent_3d_pickups(clock, monkeypatch, pl, lift, frames):
    replay = FlightReplay(clock, pl, lift=lift, frames=frames)
    start = clock.now
    assert replay.run(monkeypatch)
    assert replay.visits == list(range(1, len(replay.course.seeds) + 1))
    assert replay.count == len(replay.course.seeds)
    assert clock.now - start <= replay.course.gold
    assert replay.takeoffs == 1 and replay.closed


@pytest.mark.parametrize('pl', [10041, 20041, 10053, 12081, 20018, 20040])
@pytest.mark.parametrize('frames', [(.4,), (.35, .45, .6, .35, .42, 1.1)])
def test_t02_airborne_water_or_ground_ride_reaches_each_height_without_taking_off_again(clock, monkeypatch, pl, frames):
    replay = FlightReplay(clock, pl, frames=frames)
    replay.ui.is_mounted = replay.ui.is_flying = replay.ui.is_fly_up_visible = lambda: True
    assert replay.course.kind in (0, 2)
    assert replay.run(monkeypatch)
    assert replay.visits == list(range(1, len(replay.course.seeds) + 1))
    assert replay.closed and not replay.takeoffs


@pytest.mark.parametrize('pl,down,up', [
    (10041, False, True), (10041, True, False), (12081, False, True), (10053, True, False), (20039, True, True),
])
def test_t02_level_water_or_missing_flight_controls_do_not_request_altitude(pl, down, up, monkeypatch, clock):
    replay = MountReplay(clock, pl)
    replay.ui.is_flying.return_value = down
    replay.ui.is_fly_up_visible.return_value = up
    assert replay.run(monkeypatch)
    replay.ui.fly_takeoff.assert_not_called()
    replay.stick.fly_down_hold.assert_not_called()
    replay.stick.fly_up_hold.assert_not_called()


@pytest.mark.parametrize('pl,miss', [(20134, 13), (20042, 3), (12061, 8), (10117, 23)])
@pytest.mark.parametrize('permanent', [True, False])
def test_t02_air_reenters_one_missed_seed_including_vertical_stack_and_finish(clock, monkeypatch, pl, miss, permanent):
    replay = FlightReplay(clock, pl, reject=miss, permanent=permanent)
    assert replay.run(monkeypatch) is not permanent
    assert replay.count == (miss - 1 if permanent else len(replay.course.seeds))
    assert replay.visits.count(miss) == 2
    assert replay.takeoffs == 1 and replay.closed
    assert replay.vertical == 0. and replay.motion == (0., 0.)


def test_t02_air_rechecks_grazing_score_even_if_the_next_frame_is_far_away(monkeypatch, clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 0), (0, 33, -4)), 1, 20, 40)
    ui.is_mounted.side_effect = lambda: True
    ui.minimap.update.side_effect = [_fix(0, 5.38), _fix(0, 19.9)]
    reads = []

    def frames(**kw):
        for i in range(2):
            clock.tick(.8)
            yield i

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: reads.append(clock.now) or (1, 1, 2))
    assert not race._race(ui, course, Timer(40).start())
    assert len(reads) == 2
    ui.joystick.__enter__.return_value.fly_down_hold.assert_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['arrow', 'position', 'drift', 'wrong_direction', 'score', 'global', None])
def test_t02_pl10077_occluded_cone_can_use_verified_opening_on_first_orb(clock, monkeypatch, bad):
    replay = FlightReplay(clock, 10077)
    replay.ui.is_mounted = replay.ui.is_flying = lambda: True
    replay.ui.FLY_STAMINA_LAND_MIN = .2
    positions = [(195.27, -248.95), (195.27, -248.96)]
    if bad == 'position':
        positions = [(195.27, -245.)] * 2
    if bad == 'drift':
        positions[0] = (195.72, -248.95)
    samples = [_fix(*p) for p in positions]
    for i, sample in enumerate(samples):
        sample.camera = None
        sample.local = bad != 'global'
        sample.rotation = 230. if bad == 'wrong_direction' or (bad == 'arrow' and not i) else 162. - i
    replay.ui.minimap.update = lambda *a, **k: samples[replay.frame]
    turns = []
    replay.steer = lambda angle, run=False: turns.append((replay.frame, angle))
    replay.ui.loop = lambda **kwargs: iter_frames()

    def iter_frames():
        for replay.frame in range(2):
            clock.tick(.8)
            yield

    replay.count = 0 if bad == 'score' else 1
    assert not replay.run(monkeypatch)
    assert bool(turns) == (bad is None)
    if turns:
        assert turns[0][0] == 1 and 150. <= turns[0][1] <= 175.
    assert replay.closed and not replay.takeoffs


@pytest.mark.parametrize('outcome', ['lower', 'upper', 'delayed', 'permanent', 'lost', 'interrupted'])
def test_t02_pl10077_late_pickup_at_upper_orb_cannot_identify_the_missing_one(clock, monkeypatch, outcome):
    # 18:21:43.7–45.3, W: the first unreadable frame was beside
    # seed four, then 3/13, 3/13, 4/13, 4/13. The last two fixes are
    # over seed five. Replay this section starting at score zero.
    actual = race.Course.from_spec(minigame_spec(10077))
    lower, upper, sixth = actual.seeds[3:6]
    course = replace(actual, start=lower, seeds=(lower, upper, sixth))
    samples = [((200.94, -268.48), None), ((203.01, -271.04), 0), ((205.06, -272.54), 0),
               ((206.39, -273.29), 1), ((206.43, -273.3), 1)]
    if outcome == 'delayed':
        samples += [(upper[:2], 2)]
    else:
        samples += [((206.44, -273.31), 1)] * 4
        samples += [((204.31, -270.72), 1), (lower[:2], 2 if outcome == 'lower' else 1)]
        if outcome != 'lower':
            samples += [(lower[:2], 1)] * 4
            samples += [((204.31, -270.72), 1), (upper[:2], 2 if outcome == 'upper' else 1)]
        if outcome == 'permanent':
            samples += [(upper[:2], 1)] * 12
    samples += [((214., -276.), 2), (sixth[:2], 3)]

    ui = _ui()
    ui.is_mounted.side_effect = lambda: True
    stick = ui.joystick.__enter__.return_value
    headings, descents = {}, []
    stick.steer.side_effect = lambda aim, **kw: headings.update({ui.step: aim})
    stick.fly_down_hold.side_effect = lambda: descents.append(ui.step)
    ui.is_field_combat.side_effect = lambda: outcome == 'interrupted' and ui.step == 8

    def frames(**kw):
        for ui.step, (point, value) in enumerate(samples):
            clock.tick(.4)
            ui.minimap.update.return_value = _fix(*point)
            if outcome == 'lost' and ui.step == 8:
                ui.minimap.update.return_value.local = False
            ui.score = (0, 0, 0) if value is None else (value, 3 - value, 3)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: ui.score)
    success = outcome in ('lower', 'upper', 'delayed')
    assert race._race(ui, course, Timer(40).start()) is success
    if outcome in ('lower', 'upper', 'permanent'):
        assert 318. <= headings[8] <= 322. and descents[0] == 8
        assert not any(i in headings for i in range(1, 8))
    else:
        assert not descents
    if outcome in ('upper', 'permanent'):
        assert 135. <= headings[14] <= 140.
    ui._mg_claim_all_rewards.assert_not_called()
    ui.joystick.__exit__.assert_called_once()


@pytest.mark.parametrize('bad', ['far', 'level', 'stack', 'other', 'final', 'high'])
def test_t02_no_lower_orb_revisit_on_an_unrelated_pair(bad):
    actual = race.Course.from_spec(minigame_spec(10077))
    lower, upper, sixth = actual.seeds[3:6]
    course = replace(actual, seeds=(lower, upper, sixth))
    here = (206.44, -273.31)
    height = 223.3
    assert race._late_flight_pair(course, 0, here, height)
    if bad == 'far':
        here = lower[:2]
    elif bad == 'level':
        course = replace(course, seeds=((*lower[:2], upper[2]), upper, sixth))
    elif bad == 'stack':
        course = replace(course, seeds=((*upper[:2], lower[2]), upper, sixth))
    elif bad == 'other':
        course = replace(course, kind=0)
    elif bad == 'final':
        course = replace(course, seeds=(lower, upper))
    elif bad == 'high':
        height = 243.
    assert not race._late_flight_pair(course, 0, here, height)


@pytest.mark.parametrize('free,levels,resumed', [
    (False, [0., None, None], False), (True, [0., None, None], True),
    (True, [0., None], False), (True, [0., None, 0.], False), (True, [0., 0., None], False),
])
def test_t02_pl12061_low_stamina_never_steers_before_two_clear_frames(clock, monkeypatch, free, levels, resumed):
    replay = FlightReplay(clock, 12061)
    ui = replay.ui
    ui.is_mounted = ui.is_flying = lambda: True
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.nav_fly_has_stamina = not free
    ui.flight_stamina = lambda: levels[replay.frame]
    turns = []
    replay.steer = lambda angle, run=False: turns.append(replay.frame)

    def frames(**kw):
        for replay.frame in range(len(levels)):
            clock.tick(.5)
            yield

    ui.loop = frames
    assert not replay.run(monkeypatch)
    assert turns == ([2] if resumed else [])
    assert replay.closed and not replay.takeoffs and not replay.count


def test_t02_air_prediction_waits_for_counter_without_chaining_guesses(monkeypatch, clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 4), (0, 16, -2.5), (0, 24, 1)), 1, 20, 40)
    ui.minimap.update.side_effect = [_fix(0, z) for z in [0, 8, 16, 24, 24, 24, 24]]
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 0, 0))

    def frames(**kw):
        for _ in range(7):
            clock.tick(1.)
            yield None

    ui.loop.side_effect = frames
    assert not race._race(ui, course, Timer(40).start())
    assert ui.joystick.__enter__.return_value.steer.call_count == 2
    ui.joystick.__exit__.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('failure', ['combat', 'popup', 'lost', 'global', 'lock', 'stamina', 'ground', 'no_hud'])
def test_t02_air_interrupt_cannot_claim_or_keep_steering(clock, monkeypatch, failure):
    replay = FlightReplay(clock, 10107)
    ui = replay.ui
    if failure == 'combat':
        ui.is_field_combat = lambda: replay.frame > 1
    if failure == 'popup':
        ui.appear = lambda a: a == race.POPUP_CONFIRM and replay.frame > 1
    if failure == 'lost':
        ui.minimap.update = lambda *a, **k: SimpleNamespace(position=None)
    if failure == 'global':
        ui.minimap.update = lambda *a, **k: SimpleNamespace(position=(1, 2), camera=3, local=False)
    if failure == 'lock':
        ui.is_fly_up_locked = lambda: replay.frame > 1
    if failure == 'stamina':
        ui.FLY_STAMINA_LAND_MIN = .2
        ui.flight_stamina = lambda: .1
    if failure == 'ground':
        ui.is_flying = lambda: False
    if failure == 'no_hud':
        ui._mg_is_challenge_hud = lambda: False
    assert not replay.run(monkeypatch)
    assert replay.count == 0 and replay.closed
    assert replay.vertical == 0. and replay.motion == (0., 0.)


class MountReplay:
    """Integrate requested joystick headings. Count seeds on the game side, independently of controller progress."""

    def __init__(self, clock, pl, *, frame=.4, speed=race.MountMotion.RUN_SPEED, reject=None, stuck=False,
                 always_miss=False, lag=race.MountMotion.INPUT_LAG):
        self.clock = clock
        self.course = race.Course.from_spec(minigame_spec(pl))
        # PL10048 at 11:03:09 and PL10039 at 09:13:12, after the automatic starting movement.
        self.pos = {10048: (-498.5, -86.7), 10039: (-402.82, -457.23)}.get(pl, self.course.start[:2])
        self.frame, self.speed = frame, speed
        self.lag = lag
        self.reject = reject
        self.stuck = stuck
        self.always_miss = always_miss
        self.count = self.misses = self.frames = 0
        self.heading = self.applied = None
        self.steers = self.releases = 0
        self.visits = []
        self.inside = False
        self.ui = _ui()
        self.ui.loop.side_effect = self.loop
        self.ui.is_mounted.side_effect = lambda: True
        self.ui.is_flying.return_value = False
        self.ui._mg_is_challenge_hud.side_effect = lambda: self.count < len(self.course.seeds)
        self.ui.minimap.update.side_effect = lambda *a, **k: _fix(*self.pos)
        self.ui._nav_mount_dash_due.return_value = False
        self.ui.is_field_combat.return_value = False
        self.stick = self.ui.joystick.__enter__.return_value
        self.stick.steer.side_effect = self.steer
        self.stick.release.side_effect = self.release

    def steer(self, angle, **kw):
        self.steers += 1
        self.heading = angle

    def release(self):
        self.releases += 1
        self.heading = None

    def _move(self, dt, heading):
        if heading is None or self.stuck:
            return
        steps = max(1, math.ceil(dt * self.speed / .25))
        dx = math.sin(math.radians(heading)) * dt * self.speed / steps
        dz = math.cos(math.radians(heading)) * dt * self.speed / steps
        for _ in range(steps):
            self.pos = self.pos[0] + dx, self.pos[1] + dz
            if self.count >= len(self.course.seeds):
                break
            gap = math.dist(self.pos, self.course.seeds[self.count][:2])
            # Synthetic contact circle. It models the counter as a separate observation,
            # and can reject a geometrically valid crossing just as PL20040 did.
            if gap > 2.4:
                self.inside = False
            elif not self.inside:
                self.inside = True
                self.visits.append(self.count + 1)
                if self.count + 1 == self.reject and (self.misses == 0 or self.always_miss):
                    self.misses += 1
                    continue
                self.count += 1
                self.inside = False

    def loop(self, **kw):
        timeout = kw.get('timeout')
        if timeout:
            timeout.start()
        start = self.clock.now
        while self.clock.now - start < self.course.limit + 1.:
            self._move(self.lag, self.applied)
            self._move(self.frame - self.lag, self.heading)
            self.applied = self.heading
            self.clock.tick(self.frame)
            self.frames += 1
            if timeout and timeout.reached():
                break
            yield None

    def read(self, image):
        total = len(self.course.seeds)
        return self.count, total - self.count, total

    def run(self, monkeypatch):
        monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', self.read)
        return race._race(self.ui, self.course, Timer(self.course.limit).start())


@pytest.mark.parametrize('pl', [10048, 10039, 20117])
@pytest.mark.parametrize('frame', [.3, .4, .55, .8])
@pytest.mark.parametrize('skip', ['none', 'third', 'last'])
def test_t02_closed_loop_replays_require_every_pickup(clock, monkeypatch, pl, frame, skip):
    # This is a planar control test, not a claim about terrain, mount speed or live scoring.
    total = len(race.Course.from_spec(minigame_spec(pl)).seeds)
    reject = {'none': None, 'third': 3, 'last': total}[skip]
    model = MountReplay(clock, pl, frame=frame, reject=reject)
    assert model.run(monkeypatch)
    assert model.count == total
    expected = list(range(1, total + 1))
    if reject is not None:
        expected.insert(reject, reject)
    assert model.visits == expected
    assert model.frames * frame < model.course.limit
    model.ui._mg_claim_all_rewards.assert_not_called()
    model.ui._mg_dismount.assert_not_called()
    model.stick.dash.assert_not_called()
    model.ui.joystick.__exit__.assert_called_once()
    model.ui.device.screenshot_interval_set.assert_called_with()


@pytest.mark.parametrize('pl', [10048, 10039, 20117])
@pytest.mark.parametrize('speed', [11., 13.4, 15.])
def test_t02_boost_can_cover_two_nearby_seeds_in_one_slow_frame(clock, monkeypatch, pl, speed):
    # PL10039 drifted 27.5 m between 09:13:20.87 and 09:13:22.92 (~13.4m/s).
    # Exercise the same speed on each layout without assuming a real boost lasts
    # the whole course. In particular PL10048 starts with a 7.64 m spacing.
    model = MountReplay(clock, pl, frame=.8, speed=speed)
    assert model.run(monkeypatch)
    assert model.visits == list(range(1, len(model.course.seeds) + 1))
    model.ui.joystick.__exit__.assert_called_once()


@pytest.mark.parametrize('pl', [s.id for s in minigame_specs(types=[2]) if race.Course.from_spec(s).kind in (0, 2)])
@pytest.mark.parametrize('lag', [.1, .3])
def test_t02_boost_and_delayed_steering_on_ground_and_water(clock, monkeypatch, pl, lag):
    # One second at 13.4 m/s exceeds the normal 12 m interpolation window.
    # PL10048 can pass the first two seeds together and PL10039 the final pair.
    model = MountReplay(clock, pl, frame=1., speed=13.4, lag=lag)
    assert model.run(monkeypatch)
    assert model.visits == list(range(1, len(model.course.seeds) + 1))
    model.ui._mg_claim_all_rewards.assert_not_called()
    model.ui.joystick.__exit__.assert_called_once()


@pytest.mark.parametrize('previous,here,interval,expected', [
    ((0, 0), (0, 13.4), 1., True), ((0, 0), (0, 13.4), .3, False),
    ((0, 0), (0, 13.4), 1.8, False), ((0, 0), (0, 20.), 1., False),
    ((2., 0), (2., 13.4), 1., False), (None, (0, 13.4), 1., False),
])
def test_t02_extended_crossing_must_be_close_and_physically_plausible(previous, here, interval, expected):
    assert race._boost_crossing(previous, here, (0., 6., 0.), interval) is expected
    assert not race.crossed(previous, here, (0., 6., 0.))


@pytest.mark.parametrize('previous,here,interval,expected', [
    ((0., 0.), (0., 14.), 1., True), ((0., 0.), (0., 11.), 1., False),
    ((10., 2.), (0., 14.), 1., False), ((0., 10.), (0., 15.), 1., False),
    ((0., 0.), (0., 14.), .25, False), (None, (0., 14.), 1., False),
])
def test_t02_final_pair_must_cross_in_order_and_end_inside_last_seed(previous, here, interval, expected):
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 5, 0), (0, 14, 0)), 0, 30, 50)
    assert race._finish_pair(previous, here, course, interval) is expected


@pytest.mark.parametrize('pl', [10048, 10039, 20117])
@pytest.mark.parametrize('failure', ['blocked', 'third', 'last'])
def test_t02_persistent_failure_exits_without_stuck_input(clock, monkeypatch, pl, failure):
    total = len(race.Course.from_spec(minigame_spec(pl)).seeds)
    reject = {'blocked': None, 'third': 3, 'last': total}[failure]
    model = MountReplay(clock, pl, reject=reject, stuck=failure == 'blocked', always_miss=True)
    assert not model.run(monkeypatch)
    assert model.count == (0 if reject is None else reject - 1)
    assert model.misses == (0 if reject is None else 2)
    assert model.frames * model.frame < model.course.limit
    model.ui._mg_claim_all_rewards.assert_not_called()
    model.ui.joystick.__exit__.assert_called_once()
    model.ui.device.screenshot_interval_set.assert_called_with()


@pytest.mark.parametrize('failure', ['popup', 'combat', 'lost', 'nonlocal', 'dismount', 'hud', 'timeout', 'exception'])
def test_t02_recross_always_releases_after_an_interruption(clock, failure):
    ui = _ui()
    course = race.Course.from_spec(minigame_spec(10048))
    x, z = course.seeds[-1][:2]
    ui.is_mounted.side_effect = lambda: True
    second = _fix(x, z)
    if failure == 'popup':
        ui.appear.side_effect = [False, True]
    elif failure == 'combat':
        ui.is_field_combat.side_effect = [False, True]
    elif failure == 'lost':
        second.position = None
    elif failure == 'nonlocal':
        second.local = False
    elif failure == 'dismount':
        ui.is_mounted.side_effect = [True, False]
    elif failure == 'hud':
        ui._mg_is_challenge_hud.side_effect = [True, False]
    elif failure == 'exception':
        second = RuntimeError('frame unavailable')
    ui.minimap.update.side_effect = [_fix(x, z), second]
    ui.loop.side_effect = lambda **kw: range(1 if failure == 'timeout' else 2)
    stick = ui.joystick.__enter__.return_value
    args = stick, ui, course, len(course.seeds) - 1, (x + 5., z), Timer(10.).start()
    if failure == 'exception':
        with pytest.raises(RuntimeError, match='frame unavailable'):
            race._recross(*args)
    else:
        assert not race._recross(*args)
    stick.steer.assert_called_once()
    assert stick.method_calls[-1][0] == 'release'
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('raw', [(0, 0, 0), (0, 1, 1), (12, 3, 15)])
def test_t02_last_location_does_not_override_active_unreadable_or_wrong_count(clock, monkeypatch, raw):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 7, 0),), 0, 30, 50)
    ui.minimap.update.return_value = _fix(0, 7)
    ui.loop.side_effect = lambda **kw: range(3)
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: raw)
    assert not race._race(ui, course, Timer(50).start())
    ui.joystick.__enter__.return_value.steer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('transition', ['score', 'world'])
def test_t02_last_pickup_can_register_after_the_coordinate_crossing(clock, monkeypatch, transition):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 7, 0),), 0, 30, 50)
    ui.minimap.update.return_value = _fix(0, 7)
    ui.loop.side_effect = lambda **kw: range(3)
    ui._mg_is_challenge_hud.side_effect = [True, True, transition != 'world']
    readings = iter([(0, 0, 0), (1, 0, 1), (1, 0, 1)])
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: next(readings))
    assert race._race(ui, course, Timer(50).start())
    ui.joystick.__enter__.return_value.steer.assert_not_called()
    ui.joystick.__enter__.return_value.release.assert_called_once()
