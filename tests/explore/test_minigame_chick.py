"""T05. Reconcile transformation and seed pickup with the actual challenge HUD."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tasks.explore.minigames import chick
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import DONE, FAILED, SKIP


def _ui():
    ui = MagicMock()
    ui.loop.side_effect = lambda **kwargs: range(5)
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button: button == chick.MG_SUBMAP_CHALLENGE_CHECK
    ui.interact_rows.return_value = [SimpleNamespace(center=(825, 365), button='奇波变身')]
    ui.handle_guide_card.return_value = False
    ui._mg_move_to.return_value = True
    ui._mg_claim_all_rewards.return_value = DONE
    ui._mg_is_challenge_hud.return_value = False
    ui.minimap.position = None
    ui.minimap.update.return_value = SimpleNamespace(position=(0, 0), similarity=.9, inlier=.8)
    ui.nav_height_here.return_value = None
    ui.is_field_combat.return_value = False
    return ui


def test_t05_all_layouts_use_seed_tags_and_tiers(monkeypatch):
    layouts = minigame_specs(types=[5])
    assert len(layouts) == 7
    seen = []
    monkeypatch.setattr(chick, '_start', lambda ui, total: True)
    monkeypatch.setattr(chick, '_collect', lambda ui, spec, seeds: seen.append(seeds) or FAILED)
    for spec in layouts:
        ui = _ui()
        assert chick.chick_seeds(ui, spec) == FAILED
        expected = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021410)]
        assert seen[-1] == expected
        assert len(expected) == int(spec.parsed_params()['tier3'])
        assert ui._mg_move_to.call_args.args[1] == spec.object_world_pos(spec.objects_by_tag('npc')[0])
        ui.device.click.assert_called_once_with('奇波变身')
        ui._mg_claim_all_rewards.assert_not_called()


def test_t05_incomplete_layout_never_acts():
    spec = minigame_spec(10101)
    ui = _ui()
    assert chick.chick_seeds(ui, replace(spec, int_param='maxGoals#18|tier3#3')) == SKIP
    assert chick.chick_seeds(ui, replace(spec, objects=spec.objects[1:])) == SKIP
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', ['empty', 'two_rows', 'moving', 'stuck'])
def test_t05_only_one_confirmed_transform_row_is_tapped(bad):
    spec = minigame_spec(10101)
    ui = _ui()
    if bad == 'moving':
        ui.interact_rows.side_effect = [[SimpleNamespace(center=(805, y))] for y in range(285, 386, 20)]
    elif bad == 'stuck':
        ui._mg_move_to.return_value = False
    else:
        ui.interact_rows.return_value *= 0 if bad == 'empty' else 2
    assert chick.chick_seeds(ui, spec) == FAILED
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_unknown_dialog_never_confirms_or_chases_rewards():
    ui = _ui()
    ui.appear.side_effect = lambda btn: btn == chick.POPUP_CONFIRM
    assert chick.chick_seeds(ui, minigame_spec(10101)) == FAILED
    ui._mg_try_start_intro_drawer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    assert ui._mg_move_to.call_count == 1


def test_t05_pl10101_realign_outside_the_pair_before_two_identical_reads():
    spec = minigame_spec(10101)
    ui = _ui()
    ui.minimap.position = (-364.73, -351.90)
    ui.minimap.update.return_value.position = ui.minimap.position
    ui.nav_height_here.return_value = 105.3
    row = SimpleNamespace(center=(825, 365), button='奇波变身')
    ui.interact_rows.side_effect = [[], [], [], [], [], [row], [row]]
    assert chick._engage(ui, spec, spec.pos)
    assert ui._mg_move_to.call_count == 2
    alternate = ui._mg_move_to.call_args.args[1]
    assert alternate[0] > spec.pos[0] and alternate[1] > spec.pos[1]
    assert ui._mg_move_to.call_args.kwargs['speed'] == 'walk'
    assert ui._mg_move_to.call_args.kwargs['timeout'] <= 5
    ui._mg_face_nearby.assert_called_once()
    assert ui.interact_rows.call_count == 7
    ui.device.click.assert_called_once_with('奇波变身')


def test_t05_no_extra_movement_on_wrong_layer_or_missing_fix():
    spec = minigame_spec(10101)
    ui = _ui()
    ui.minimap.position = spec.pos[:2]
    ui.nav_height_here.return_value = spec.pos[2] + 8
    assert not chick._engage(ui, spec, spec.pos)
    ui._mg_move_to.assert_not_called()
    ui.nav_height_here.return_value = spec.pos[2]
    ui.minimap.update.return_value.position = None
    ui.interact_rows.return_value = []
    assert not chick._engage(ui, spec, spec.pos)
    assert ui._mg_move_to.call_count == 1
    ui._mg_face_nearby.assert_not_called()
    ui.device.click.assert_not_called()


def test_t05_reposition_alone_never_confirms_missing_prompt():
    spec = minigame_spec(10101)
    ui = _ui()
    ui.minimap.update.return_value.position = (-364.73, -351.90)
    ui.interact_rows.return_value = []
    assert not chick._engage(ui, spec, spec.pos)
    assert ui._mg_move_to.call_count == 2
    assert ui.interact_rows.call_count == 10
    ui.device.click.assert_not_called()


def test_t05_waits_for_matching_total_and_two_zeroes(monkeypatch):
    ui = _ui()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda btn: btn in (chick.MG_EXIT, chick.MG_CHALLENGE_CHECK)
    ui._mg_try_start_intro_drawer.return_value = True
    samples = iter([(0, 10, 10), (0, 18, 18), (0, 18, 18)])
    monkeypatch.setattr(chick.OCR_SEEDS, 'ocr_single_line', lambda _: next(samples))
    assert chick._start(ui, 18)
    ui._mg_try_start_intro_drawer.assert_called_once()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('reply, times', [
    ('我就不能辜负菜鸡的期待了。', 1), ('帮助呱呱', 0), ('购买', 0),
])
def test_t05_only_takes_the_seed_challenge_reply_twice_seen(monkeypatch, reply, times):
    ui = _ui()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda btn: btn in (chick.STORY_HIDE, chick.STORY_SKIP)
    ui.loop.side_effect = lambda **kwargs: range(2)
    rows = [SimpleNamespace(ocr_text='抱歉，我还有点事...', button='leave'),
            SimpleNamespace(ocr_text=reply, button='accept')]
    monkeypatch.setattr(chick.OCR_REPLIES, 'detect_and_ocr', lambda image: rows)
    assert not chick._start(ui, 18)
    assert ui.click_interval.call_count == times
    if times:
        ui.click_interval.assert_called_once_with('accept', interval=2)


def _transformed():
    ui = _ui()
    ui.is_in_main.return_value = False
    ui.appear.side_effect = lambda button: button in (
        chick.MG_SUBMAP_CHALLENGE_CHECK, chick.MG_SUBMAP_RESTART, chick.CHICK_SEED_LABEL, chick.CHICK_FLIGHT,
    )
    ui.minimap.update.return_value = SimpleNamespace(plane=100000, position=(-362.7, -352.), local=True,
                                                    inlier=.75, similarity=.95, camera=257.)
    return ui


@pytest.mark.parametrize('digits, expected', [
    ('0118', 0), ('0718', 0), ('0/18', 0), ('10／18', 10), ('18118', 18),
    ('19118', None), ('0119', None), ('118', None), ('0/1', None), ('1O/18', None),
])
def test_t05_validates_the_total_before_repairing_the_slash(digits, expected):
    assert chick._parse_seeds(digits, 18) == expected


@pytest.mark.parametrize('text, right, goal, expected', [
    ('', '00', '18', 0), ('?', '01', '18', 1), ('', '18', '18', 18),
    ('0/19', '01', '18', None), ('0119', '00', '18', None), ('', '01', '19', None),
    ('', '品I', '18', None), ('', '19', '18', None), ('', '1', '18', None),
])
def test_t05_scoreboard_recovery_requires_exact_gold_total(monkeypatch, text, right, goal, expected):
    ui = _transformed()
    monkeypatch.setattr(chick.OCR_WORLD_SEEDS, 'ocr_single_line', lambda _: text)
    monkeypatch.setattr(chick.OCR_SEED_SCORE, 'ocr_single_line', lambda _: right)
    monkeypatch.setattr(chick.OCR_SEED_GOAL, 'ocr_single_line', lambda _: goal)
    assert chick._score(ui, 18) == expected


def test_t05_transformation_starts_directly_after_story_without_a_drawer(monkeypatch):
    ui = _transformed()
    values = iter(['0119', '0118', '0/18'])
    monkeypatch.setattr(chick.OCR_WORLD_SEEDS, 'ocr_single_line', lambda _: next(values))
    assert chick._start(ui, 18)
    ui._mg_try_start_intro_drawer.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['missing_map', 'missing_ability', 'stale', 'no_heading', 'wrong_plane', 'popup'])
def test_t05_no_dead_reckoning_or_loot(monkeypatch, bad):
    ui = _transformed()
    fix = ui.minimap.update.return_value
    if bad == 'missing_map':
        fix.position = None
    if bad == 'stale':
        fix.local = False
    if bad == 'missing_ability':
        ui.appear.side_effect = lambda btn: btn in (chick.MG_SUBMAP_RESTART, chick.CHICK_SEED_LABEL)
    if bad == 'no_heading':
        fix.camera = None
    if bad == 'wrong_plane':
        fix.plane = 101000
    if bad == 'popup':
        ui.appear.side_effect = lambda btn: True
    monkeypatch.setattr(chick, 'walk_pulse', lambda *args: pytest.fail('unverified movement'))
    monkeypatch.setattr(chick, '_score', lambda *args: 0)
    assert chick._collect(ui, minigame_spec(10101), [(-362.349, -348.236, 106.098)]) == FAILED
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('reward', [DONE, FAILED])
def test_t05_stacked_seeds_need_matching_count_then_gold_reward(monkeypatch, reward):
    spec = minigame_spec(10101)
    ui = _transformed()
    ui._mg_claim_all_rewards.return_value = reward
    samples = iter([2, 2, 3, 3])
    seed_points = [(1, 0, 109), (1, 0, 106), (4, 0, 109)]
    ui.minimap.update.side_effect = [
        SimpleNamespace(plane=100000, position=(x, 0), local=True, similarity=.95, inlier=.7, camera=10)
        for x in (1, 1, 1, 1, 4, 4)
    ]
    ui.is_in_main.return_value = True
    monkeypatch.setattr(chick, '_score', lambda *_: next(samples))
    assert chick._collect(ui, spec, seed_points) == reward
    assert seed_points == []
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_called_once_with(spec, require_chest=True)


def test_t05_pl10101_first_seed_uses_current_cone_and_auto_release(monkeypatch):
    spec = minigame_spec(10101)
    ui = _transformed()
    seeds = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]
    pulses = []
    monkeypatch.setattr(chick, 'walk_pulse', lambda *args: pulses.append(args))
    monkeypatch.setattr(chick.OCR_WORLD_SEEDS, 'ocr_single_line', lambda _: '0118')
    assert chick._collect(ui, spec, seeds) == FAILED
    assert pulses[0][1] % 360 == pytest.approx(111, abs=1.)
    assert pulses[0][2] == 450
    assert len(seeds) == 18
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_wrong_seed_increment_cannot_skip_unrelated_stacks(monkeypatch):
    ui = _transformed()
    first = (-362.7, -352., 106.)
    seeds = [first, (-368., -357., 109.)]
    monkeypatch.setattr(chick, '_score', lambda *_: 2)
    assert chick._collect(ui, minigame_spec(10101), seeds) == FAILED
    assert len(seeds) == 2
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_watchdog_prevents_stale_input_after_timeout(monkeypatch, clock):
    ui = _transformed()
    ui.loop.side_effect = lambda **kwargs: clock.tick(181) or range(3)
    monkeypatch.setattr(chick, 'walk_pulse', lambda *a: pytest.fail('expired challenge'))
    assert chick._collect(ui, minigame_spec(10101), [(-362.349, -348.236, 106.098)]) == FAILED
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_column_flight_only_after_two_stable_fixes_and_score_reads(monkeypatch, clock):
    ui = _transformed()
    spec = minigame_spec(10101)
    pulses = []

    def advance(**kwargs):
        for i in range(5):
            clock.tick(.8)
            yield i

    ui.loop.side_effect = advance
    samples = iter([1, 1, 2, 2])
    monkeypatch.setattr(chick, '_score', lambda *_: next(samples))
    monkeypatch.setattr(chick, 'walk_pulse', lambda *args: pulses.append(args))
    result = chick._pick_up(ui, spec, (-362.7, -352., 109.), 18, 1, 106., chick.Timer(150).start())
    assert result == 2 and not pulses
    ui.device.click.assert_called_once_with(chick.CHICK_FLIGHT)


@pytest.mark.parametrize('bad', ['none', 'heading', 'drift', 'no_score', 'popup', 'lost'])
def test_t05_last_confirmed_frame_only_saves_one_sample_when_the_next_fix_agrees(monkeypatch, bad):
    ui = _transformed()
    spec = minigame_spec(10101)
    ui.loop.side_effect = lambda **kwargs: range(1)
    fix = ui.minimap.update.return_value
    prior = SimpleNamespace(position=fix.position, camera=fix.camera)
    if bad == 'heading':
        fix.camera += 30
    if bad == 'drift':
        fix.position = (fix.position[0] + .7, fix.position[1])
    if bad == 'lost':
        fix.local = False
    if bad == 'popup':
        ui.appear.side_effect = lambda _: True
    monkeypatch.setattr(chick, '_score', lambda *_: None if bad == 'no_score' else 1)
    sent = []
    monkeypatch.setattr(chick, 'walk_pulse', lambda *args: sent.append(args))
    result = chick._pick_up(ui, spec, (-368.548, -357.542, 105.774), 18, 1, 106.,
                            chick.Timer(150).start(), previous_fix=prior)
    assert result is None
    assert len(sent) == int(bad == 'none')


@pytest.mark.parametrize('frames,expected', [(1, None), (2, 4)])
def test_t05_new_pickup_always_needs_two_fresh_counter_reads(monkeypatch, frames, expected):
    ui = _transformed()
    ui.loop.side_effect = lambda **kw: range(frames)
    prior = ui.minimap.update.return_value
    monkeypatch.setattr(chick, '_score', lambda *_: 4)
    result = chick._pick_up(ui, minigame_spec(10101), (*prior.position, 112.35), 18, 3, 108.836,
                            chick.Timer(150).start(), previous_fix=prior, same_column=True)
    assert result == expected
    ui.device.click.assert_not_called()


def test_t05_never_returns_to_login_during_a_live_seed_countdown(monkeypatch, clock):
    ui = _transformed()

    def advance(**kwargs):
        for _ in range(3):
            clock.tick(3.2)
            yield None

    ui.loop.side_effect = advance
    times = iter(('01:02', '00:59', '00:56'))
    monkeypatch.setattr(chick.OCR_CHICK_TIME, 'ocr_single_line', lambda _: next(times))
    chick._wait_for_end(ui)
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()
    assert ui.device.stuck_record_clear.call_count == 2


def test_t05_10101_low_stack_bypasses_the_chick_and_the_market_stall():
    import math

    spec = minigame_spec(10101)
    first, stack = (-362.46, -347.89), (-368.548, -357.542)
    path = [first, *chick._bypass_pair(spec, first, stack), stack]
    assert len(path) == 4
    assert path[1][0] > first[0]  # 06:29:48: screen-left of the chick, opposite the stall
    assert chick.bearing(first, path[1]) - 218 == pytest.approx(-50, abs=2)
    for start, end in zip(path, path[1:]):
        for obj in spec.objects_by_tag('npc', 'qb'):
            point = spec.object_world_pos(obj)[:2]
            for i in range(21):
                here = tuple(a + (b - a) * i / 20 for a, b in zip(start, end))
                assert math.dist(here, point) > 2
    assert chick._bypass_pair(spec, (-363.22, -352.16), (-362.349, -348.236)) == []
    assert chick._bypass_pair(spec, stack, (-368.548, -357.542)) == []


def test_t05_10101_bypass_rechecks_the_position_and_does_not_count_a_detour(monkeypatch, clock):
    ui = _transformed()
    spec = minigame_spec(10101)
    first, stack = (-362.46, -347.89), (-368.548, -357.542, 105.774)
    via = chick._bypass_pair(spec, first, stack)
    frames = [first, first, via[0], via[0], via[1], via[1], stack[:2], stack[:2]]

    def advance(**kwargs):
        for p in frames:
            clock.tick(.65)
            ui.minimap.update.return_value = SimpleNamespace(plane=100000, position=p, local=True,
                                                            inlier=.75, similarity=.95, camera=218.)
            yield p

    ui.loop.side_effect = advance
    scores = iter((1, 1, 1, 1, 1, 1, 2, 2))
    monkeypatch.setattr(chick, '_score', lambda *_: next(scores))
    pulses = []
    monkeypatch.setattr(chick, 'walk_pulse', lambda _device, angle, ms: pulses.append((angle, ms)))
    count = chick._pick_up(ui, spec, stack, 18, 1, 106.098, chick.Timer(150).start(), via=via)
    assert count == 2 and len(pulses) == 3
    assert pulses[0][0] < -40 and pulses[-1][0] > 30
    assert all(100 <= ms <= 1150 for _, ms in pulses)
    ui.device.click.assert_not_called()


def test_pl10101_count_after_coasting_past_first_seed_needs_a_real_crossing():
    target = (-362.349, -348.236, 106.098)
    origin = (-362.71, -352.03)
    assert chick._crossed_seed(origin, (-362.6, -345.6), target, 1.15)
    assert not chick._crossed_seed(origin, (-362.6, -350.9), target, 1.15)
    assert not chick._crossed_seed((-364.3, -352.), (-364.3, -346.), target, 1.15)
    assert not chick._crossed_seed(origin, (-362.6, -345.6), target, .3)
    assert not chick._crossed_seed(None, (-362.6, -345.6), target, 1.15)


@pytest.mark.parametrize('fault', ['moved', 'changed_score', 'popup', 'combat_hud', 'lost_map'])
def test_t05_blocked_column_needs_two_fresh_unchanged_scores(monkeypatch, fault):
    ui = _transformed()
    spec = minigame_spec(10101)
    if fault == 'moved':
        ui.minimap.update.side_effect = [
            SimpleNamespace(plane=100000, position=(i, 1), local=True, similarity=.95, inlier=.8, camera=218.)
            for i in range(5)]
    elif fault == 'popup':
        ui.appear.side_effect = lambda _: True
    elif fault == 'combat_hud':
        ui.appear.side_effect = lambda _: False
    elif fault == 'lost_map':
        ui.minimap.update.return_value.local = False
    readings = iter([1, 2] if fault == 'changed_score' else [1] * 5)
    monkeypatch.setattr(chick, '_score', lambda *_: next(readings))
    assert not chick._can_change_target(ui, spec, 18, 1, chick.Timer(150).start())
    ui.device.click.assert_not_called()


def test_t05_10101_collision_defers_the_whole_column_without_credit(monkeypatch):
    ui = _transformed()
    spec = minigame_spec(10101)
    first = (-362.349, -348.236, 106.098)
    low, high = (-368.548, -357.542, 105.774), (-368.548, -357.542, 108.836)
    alternative = (-355.364, -357.99, 107.245)
    seeds = [first, low, high, alternative]
    ui.minimap.update.return_value.position = first[:2]
    played = []

    def pick_up(_ui, _spec, target, total, collected, *a, **k):
        played.append((target, collected))
        if target == low and collected == 1:
            return None
        ui.minimap.update.return_value.position = target[:2]
        return collected + 1

    ui.is_in_main.return_value = True
    monkeypatch.setattr(chick, '_pick_up', pick_up)
    monkeypatch.setattr(chick, '_score', lambda *_: 1)
    assert chick._collect(ui, spec, seeds) == DONE
    assert played == [(first, 0), (low, 1), (alternative, 1), (low, 2), (high, 3)]
    assert not seeds
    ui._mg_claim_all_rewards.assert_called_once()


def test_t05_stalled_route_stops_after_one_return_pass(monkeypatch):
    ui = _transformed()
    spec = minigame_spec(10101)
    seeds = [(x, 0, 106.) for x in range(3)]
    ui.minimap.update.return_value.position = (0., 0.)
    pickups = MagicMock(side_effect=[1, None, None, None, None])
    monkeypatch.setattr(chick, '_pick_up', pickups)
    monkeypatch.setattr(chick, '_score', lambda *_: 1)
    assert chick._collect(ui, spec, seeds) == FAILED
    assert pickups.call_count == 5
    assert len(seeds) == 2
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_10101_landing_at_the_log_collects_two_seeds_of_the_same_column(monkeypatch, clock):
    spec = minigame_spec(10101)
    remaining = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')][1:4]
    target = remaining[-1]
    here = (-369.61, -339.35)
    assert chick._column_pickup(here, target, remaining, 2)
    assert not chick._column_pickup(here, target, [target], 2)
    assert not chick._column_pickup(here, target, [*remaining, (-371., -340., 106.)], 2)
    assert not chick._column_pickup((-370., -340.), target, remaining, 2)
    # 10:03:28: two stable reads at 6, then the chick landed beside a log.
    frames = [((-369.63, -339.30), 6), ((-369.62, -339.31), 6),
              ((-369.60, -339.34), 8), (here, 8)]
    ui = _transformed()

    def replay(**kw):
        for position, count in frames:
            clock.tick(.7)
            ui.minimap.update.return_value.position = position
            ui.device.image = count
            yield None

    ui.loop.side_effect = replay
    monkeypatch.setattr(chick, '_score', lambda ui, _: ui.device.image)
    monkeypatch.setattr(chick, 'walk_pulse', MagicMock())
    assert chick._pick_up(ui, spec, target, 18, 6, 112.35, chick.Timer(150).start(), remaining=remaining) == 8
    chick.walk_pulse.assert_called_once()
    ui.device.click.assert_not_called()


def test_t05_10101_two_seconds_after_launch_can_still_show_the_old_score(monkeypatch, clock):
    ui = _transformed()
    spec = minigame_spec(10101)
    ui.minimap.update.return_value.position = (-368.18, -358.08)
    target = (-368.548, -357.542, 108.836)

    def replay(**kw):
        for _ in range(7):
            clock.tick(.7)
            yield None

    ui.loop.side_effect = replay
    samples = iter((2, 2, 2, 2, 2, 4, 4))
    monkeypatch.setattr(chick, '_score', lambda *_: next(samples))
    monkeypatch.setattr(chick, 'walk_pulse', lambda *args: pytest.fail('must wait for vertical movement'))
    assert chick._pick_up(ui, spec, target, 18, 2, 105.774, chick.Timer(150).start()) == 4
    ui.device.click.assert_called_once_with(chick.CHICK_FLIGHT)


def test_t05_remaining_seed_at_same_log_needs_another_verified_increment(monkeypatch, clock):
    ui = _transformed()
    spec = minigame_spec(10101)
    ui.minimap.update.return_value.position = (-369.61, -339.35)
    target = (-368.512, -337.316, 107.256)

    def replay(**kw):
        for _ in range(6):
            clock.tick(.8)
            yield None

    ui.loop.side_effect = replay
    samples = iter((8, 8, 8, 8, 9, 9))
    monkeypatch.setattr(chick, '_score', lambda *_: next(samples))
    monkeypatch.setattr(chick, 'walk_pulse', MagicMock())
    score = chick._pick_up(ui, spec, target, 18, 8, 109.7, chick.Timer(150).start(),
                           remaining=[target], same_column=True)
    assert score == 9
    chick.walk_pulse.assert_called_once()
    ui.device.click.assert_called_once_with(chick.CHICK_FLIGHT)


def test_t05_10101_accelerates_only_after_collecting_a_vertical_stack(monkeypatch):
    ui = _transformed()
    spec = minigame_spec(10101)
    seeds = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]
    ui.minimap.update.return_value.position = (-363.23, -353.42)
    ids = {point: i for i, point in enumerate(seeds)}
    calls = []

    def pickup(ui, spec, target, total, collected, height, budget, **kw):
        calls.append((ids[target], kw['same_column'], kw['airborne']))
        if collected == 8:
            return 18  # Impossible gain at a single column. Stop without claiming.
        ui.minimap.update.return_value.position = target[:2]
        if collected == 6:
            ui.minimap.update.return_value.position = (-369.61, -339.35)
        return {0: 1, 1: 2, 2: 4, 4: 5, 5: 6, 6: 8}[collected]

    monkeypatch.setattr(chick, '_pick_up', pickup)
    assert chick._collect(ui, spec, seeds) == FAILED
    assert calls == [(0, False, False), (7, False, False), (6, True, False), (8, False, True),
                     (4, False, True), (3, False, True), (1, True, False)]
    assert len(seeds) == 10
    ui._mg_claim_all_rewards.assert_not_called()


def test_t05_10101_clear_corner_and_short_airborne_segments(monkeypatch):
    ui = _transformed()
    spec = minigame_spec(10101)
    via = chick._bypass_pair(spec, (-362.58, -348.58), (-368.548, -357.542))
    assert chick._can_cut_corner(spec, (-359.04, -352.82), via[1])
    assert chick._can_cut_corner(spec, (-363.17, -356.93), (-368.548, -357.542))
    assert not chick._can_cut_corner(spec, (-364.74, -350.75), via[1])
    ui.minimap.update.return_value.position = (-368.20, -358.13)
    ui.loop.side_effect = lambda **kwargs: range(2)
    monkeypatch.setattr(chick, '_score', lambda *_: 4)
    pulses = []
    monkeypatch.setattr(chick, 'walk_pulse', lambda device, angle, ms: pulses.append(ms))
    for airborne in (False, True):
        assert chick._pick_up(ui, spec, (-372.388, -351.462, 112.35), 18, 4, 112.35,
                              chick.Timer(150).start(), airborne=airborne) is None
    assert pulses == [1150, 2200]


@pytest.mark.parametrize('airborne, nearby, expected', [(True, False, 5), (False, False, None), (True, True, None)])
def test_t05_10101_confirmed_airborne_seed_at_231cm(monkeypatch, clock, airborne, nearby, expected):
    ui = _transformed()
    spec = minigame_spec(10101)
    target = (-372.388, -351.462, 112.35)
    remaining = [target, (-373.798, -342.842, 112.35)]
    if nearby:
        remaining.append((-370., -354., 112.35))
    frames = [((-368.13, -357.68), 4), ((-368.12, -357.69), 4), ((-370.99, -353.54), 4),
              ((-371.45, -353.34), 5), ((-371.11, -353.37), 5), ((-371.08, -353.36), 5)]

    def replay(**kw):
        for position, count in frames:
            clock.tick(.55)
            ui.minimap.update.return_value.position = position
            ui.device.image = count
            yield None

    ui.loop.side_effect = replay
    monkeypatch.setattr(chick, '_score', lambda ui, _: ui.device.image)
    monkeypatch.setattr(chick, 'walk_pulse', MagicMock())
    assert chick._pick_up(ui, spec, target, 18, 4, 112.35, chick.Timer(150).start(),
                          remaining=remaining, airborne=airborne) == expected
    chick.walk_pulse.assert_called_once()
    ui.device.click.assert_not_called()
