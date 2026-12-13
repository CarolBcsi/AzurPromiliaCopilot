"""T02 race geometry, timed travel and challenge-state boundaries."""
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


def test_t02_flying_seeds_use_vertical_controls_without_repeated_mounting(clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 8, 4), (0, 16, -2.5)), 1, 30, 50)
    ui.minimap.update.side_effect = [_fix(0, 0), _fix(0, 8), _fix(0, 16)]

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
def test_t02_straight_sprint_only_with_navigation_clearance(safe, dashes, clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 40, 0),), 0, 30, 50)
    ui.minimap.update.side_effect = [_fix(0, 0), _fix(0, 4), _fix(0, 8), _fix(0, 40)]
    ui._nav_mount_dash_due.return_value = safe

    def frames(**kw):
        for _ in range(4):
            clock.tick(.5)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(50).start())
    assert ui.joystick.__enter__.return_value.dash.call_count == dashes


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


def test_t02_pl10039_brakes_at_missed_fourth_seed_and_reacquires_from_rest(clock):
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


def test_t02_pl10039_short_straights_need_no_extra_dash(clock):
    ui = _ui()
    course = race.Course((0, 0, 0), (0, 0, 0), ((0, 25, 0),), 0, 60, 120)
    ui.minimap.update.side_effect = [_fix(0, z) for z in (0, 5, 12, 20, 25)]
    ui._nav_mount_dash_due.return_value = True

    def frames(**kw):
        for _ in range(5):
            clock.tick(.5)
            yield None

    ui.loop.side_effect = frames
    assert race._race(ui, course, Timer(120).start())
    ui.joystick.__enter__.return_value.dash.assert_not_called()


def test_t02_stops_a_close_orbit_instead_of_chasing_around_the_seed(clock):
    ui = _ui()
    course = race.Course((5, 0, 0), (5, 0, 0), ((0, 0, 0),), 0, 60, 120)
    # A perfect half circle keeps the distance constant. The overshoot heuristic alone
    # will not catch this case. The mount controller identifies the orbit at 180 degrees.
    positions = [(5, 0), (0, 5), (-5, 0), (-5.1, 0), (0, 0)]
    ui.minimap.update.side_effect = [_fix(*p) for p in positions]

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
        return 1, 1, 2

    def frames(**kw):
        for _ in fixes:
            clock.tick(.8)
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', score)
    assert race._race(ui, course, Timer(120).start())
    assert len(samples) >= 2
    ui.joystick.__enter__.return_value.release.assert_called()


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
        count = int(ui.step >= 3)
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
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (1, 1, 2) if ui.step >= 2 else (0, 2, 2))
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
    monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', lambda _: (0, 2, 2))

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
