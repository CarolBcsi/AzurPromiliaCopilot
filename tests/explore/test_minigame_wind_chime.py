"""T06 short flower segments, terrain breaks and evidence of the finish chest."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import runner, wind_chime as wind
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


def _ui():
    ui = MagicMock()
    ui.is_in_main.return_value = True
    ui.is_field_combat.return_value = False
    ui.is_combo.return_value = False
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui._mg_is_challenge_hud.return_value = True
    ui.match_white.return_value = False
    ui.appear.return_value = False
    ui.is_mounted.return_value = False
    ui.loop.side_effect = lambda **kwargs: range(6)
    ui.chest_count = 0
    return ui


def _fix(position):
    return SimpleNamespace(position=position, camera=3, local=True, similarity=.93, inlier=.8)


def test_t06_uses_every_melody_note_and_never_targets_controller():
    specs = minigame_specs(types=[6])
    assert len(specs) == 18
    for spec in specs:
        flowers = wind.flowers(spec)
        assert len(flowers) == len(spec.parsed_params()['FlowerTriggerMelody'].split('*'))
        assert flowers == [spec.object_world_pos(o) for o in spec.objects_by_tag('flc')]
        assert spec.object_world_pos(spec.objects_by_tag('des')[0]) not in flowers
    assert not wind.flowers(replace(specs[0], objects=()))


def test_t06_climb_requires_a_real_break_in_the_walkable_surface():
    for playable, gap in ((20215, [6]), (10169, []), (10112, []), (12066, []), (10114, []), (20219, [])):
        spec = minigame_spec(playable)
        path = [spec.pos] + wind.flowers(spec)
        walk = load_walk(spec.plane)
        assert [i for i, (a, b) in enumerate(zip(path, path[1:]), 1) if wind.climb_gap(walk, a, b)] == gap


def test_t06_requires_a_real_hud_before_walking_after_investigate():
    ui = _ui()
    spec = minigame_spec(10114)
    ui._mg_is_challenge_hud.side_effect = [False, True, False, False, False, False]
    assert wind.run_trail(ui, spec, spec.pos, wind.flowers(spec)) == FAILED
    ui.nav_walk.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_t06_pl10114_short_leg_cannot_take_a_twelve_waypoint_detour():
    ui = _ui()
    spec = minigame_spec(10114)
    path = wind.flowers(spec)[8:10]
    ui.minimap.update.side_effect = [_fix(point[:2]) for point in path]
    assert wind._sprint(ui, path, Timer(10).start())
    ui._mg_move_to.assert_not_called()
    ui.mount_set.assert_not_called()
    ui.joystick.__exit__.assert_called_once()
    ui.device.screenshot_interval_set.assert_called_with()


@pytest.mark.parametrize('bad', ['hud', 'position', 'combat', 'mount', 'timeout'])
def test_t06_stops_the_short_segments_when_unconfirmed(bad):
    ui = _ui()
    ui._mg_is_challenge_hud.return_value = bad != 'hud'
    ui.minimap.update.return_value = _fix(None if bad == 'position' else (0, 0))
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_mounted.return_value = bad == 'mount'
    assert not wind._sprint(ui, [(10, 0, 0)], Timer(0 if bad == 'timeout' else 10).start())
    ui.joystick.__exit__.assert_called_once()
    ui.interact_until_gone.assert_not_called()


def test_t06_pl20215_failed_climb_must_not_advance_to_the_reward(monkeypatch):
    ui = _ui()
    spec = minigame_spec(20215)
    path = wind.flowers(spec)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui._mg_move_to.return_value = False
    batches = []
    monkeypatch.setattr(wind, '_sprint', lambda ui, pts, budget: batches.append(list(pts)) or True)
    assert wind.run_trail(ui, spec, spec.pos, path) == FAILED
    assert batches == [path[:5]]
    assert ui._mg_move_to.call_args.args[1] == path[5]
    assert ui._mg_move_to.call_args.kwargs['allow_fly']
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('active, opened, expected', [
    (True, True, FAILED), (False, False, FAILED), (False, True, DONE),
])
def test_t06_needs_two_fixes_and_prompt_at_golden_chest(active, opened, expected):
    spec = minigame_spec(20219)
    ui = _ui()
    ui._mg_is_challenge_hud.return_value = active
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui.minimap.update.return_value = _fix(chest[:2])
    ui.interact_until_gone.return_value = opened
    assert wind._reward(ui, spec) == expected
    assert ui.chest_count == int(expected == DONE)
    if active:
        ui.interact_until_gone.assert_not_called()
    else:
        assert ui.minimap.update.call_count == 2
    ui.harvest_nearby_chests.assert_not_called()


def test_t06_sprite_action_needs_location_and_kibo_safety():
    ui = _ui()
    ui._mg_is_challenge_hud.return_value = False
    start = (0, 0, 20)
    ui.minimap.update.return_value = _fix((1, 0))
    ui.nav_height_here.return_value = 20
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    assert wind.safe_sprite_action(ui, start)
    ui.field_special_kibo.return_value = ('shiny',)
    assert not wind.safe_sprite_action(ui, start)
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = ['wild']
    assert not wind.safe_sprite_action(ui, start)
    ui.field_kibo_plates.return_value = []
    ui.nav_height_here.return_value = 9
    assert not wind.safe_sprite_action(ui, start)
    ui.minimap.update.return_value = _fix((3.5, 0))
    ui.nav_height_here.return_value = 20
    assert not wind.safe_sprite_action(ui, start)


def _entry(pl):
    ui = _ui()
    spec = minigame_spec(pl)
    starter, = spec.objects_by_spawner(6021220)
    pos = spec.object_world_pos(starter)
    ui._mg_is_challenge_hud.return_value = False
    ui.minimap.update.return_value = _fix(pos[:2])
    ui.nav_height_here.return_value = pos[2]
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.follower_set.return_value = True
    return ui, spec, starter


@pytest.mark.parametrize('pl', [20215, 20219, 10114, 10191, 10113])
def test_t06_uses_an_existing_investigate_row_before_moving(monkeypatch, pl):
    ui, spec, starter = _entry(pl)
    reads = iter([('调查', 'one'), ('调查', 'two')])
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: next(reads))
    assert wind.start_trail(ui, spec, starter) is True
    ui.device.click.assert_called_once_with('two')
    ui._mg_move_to.assert_not_called()
    ui._aim_at_puzzle_target.assert_not_called()
    ui.follower_set.assert_not_called()


def _sprite_frame(index, tent):
    image = np.full((720, 1280, 3), (40, 100, 54), np.uint8)
    if tent:
        image[160:200, 750:770] = (195, 55, 45)
        image[160:200, 770:790] = (235, 230, 215)
    image[320:350, 566:626] = 15 * index
    return image


@pytest.mark.parametrize('pl', [10114, 20215, 20219])
@pytest.mark.parametrize('bad', [
    'unchanged', 'single', 'frozen', 'stale', 'plate', 'special', 'close', 'enemy', 'combat', 'overlay',
    'popup', 'stronghold', 'other_plane', 'other_row', 'drift', 'no_hud', 'one_hud', 'jp', None,
])
def test_t06_sprite_transition_only_extends_observation_until_two_hud_frames(monkeypatch, clock, pl, bad):
    ui, spec, starter = _entry(pl)
    start = spec.object_world_pos(starter)
    fix = _fix(start[:2])
    fix.plane = spec.plane
    ui.minimap.update.return_value = fix
    ui.device.image = _sprite_frame(0, True)
    ui.is_flying.return_value = ui.is_auto_fighting.return_value = False
    monkeypatch.setattr(wind, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: ('调查', 'investigate'))
    assert wind.start_trail(ui, spec, starter) is True
    assert bool(ui._wind_investigation) == (bad != 'jp')
    if bad == 'jp':
        return
    visited = []

    def frames(skip_first, timeout):
        assert not skip_first
        assert timeout.limit == min(35., 5. + 2. * len(wind.flowers(spec)))
        for i in range(1, 10):
            clock.tick(1.)
            visited.append(i)
            ui.device.image = _sprite_frame(1 if bad == 'frozen' else i,
                                            bad == 'unchanged' or (bad == 'single' and i != 3))
            if i == 3:
                if bad == 'overlay':
                    ui.is_in_main.return_value = False
                elif bad == 'popup':
                    ui.appear.side_effect = lambda a, **kw: a == wind.POPUP_CONFIRM
                elif bad == 'stronghold':
                    ui.appear.side_effect = lambda a, **kw: a == wind.MG_STRONGHOLD_TREASURE
                elif bad == 'other_plane':
                    fix.plane = 101000 if spec.plane == 100000 else 100000
                elif bad == 'stale':
                    fix.local = False
                elif bad == 'drift':
                    fix.position = (start[0] + .6, start[1])
                elif bad == 'plate':
                    ui.field_kibo_plates.return_value = [object()]
                elif bad == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                elif bad == 'close':
                    monkeypatch.setattr(wind, '_close_plate', lambda _: True)
                elif bad == 'enemy':
                    monkeypatch.setattr(wind, 'enemy_bars', lambda _: [object()])
                elif bad == 'combat':
                    ui.is_combo.return_value = True
            ui._mg_is_challenge_hud.return_value = (i >= 8 and bad != 'no_hud' and (i == 8 or bad != 'one_hud'))
            yield None

    ui.loop.side_effect = frames
    rows = [SimpleNamespace(center=(809, 364), ocr_text='其他')] if bad == 'other_row' else []
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: rows)
    assert wind.wait_started(ui, spec, start) is (bad is None)
    if bad in ('unchanged', 'single', 'frozen'):
        assert len(visited) <= 6
    if bad is None:
        assert len(visited) == 9
    assert '_wind_investigation' not in vars(ui)
    ui.device.click.assert_called_once_with('investigate')
    ui._mg_move_to.assert_not_called()
    ui.follower_set.assert_not_called()
    ui.handle_guide_card.assert_not_called()
    ui.joystick.__enter__.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_t06_pl10114_only_one_throw_then_recheck_the_prompt(monkeypatch):
    ui, spec, starter = _entry(10114)
    ui.minimap.update.return_value = _fix((7.28, 714.41))
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda *a, **k: ('调查', 'sign') if ui.device.click.called else None)
    assert wind.start_trail(ui, spec, starter) is True
    assert [a.args[0] for a in ui.device.click.call_args_list] == [wind.FIGHT_KIBO, 'sign']
    ui.follower_set.assert_called_once_with(True)
    ui._aim_at_puzzle_target.assert_called_once()


@pytest.mark.parametrize('signal', ['special', 'plate', 'enlarged', 'combo', 'fight', 'bar', 'height', 'lost'])
def test_t06_guard_between_aim_and_throw(monkeypatch, signal):
    ui, spec, starter = _entry(10191)
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: None)

    def aim(_):
        if signal == 'special':
            ui.field_special_kibo.return_value = ('rare',)
        elif signal == 'plate':
            ui.field_kibo_plates.return_value = ['wild']
        elif signal == 'enlarged':
            monkeypatch.setattr(wind, '_close_plate', lambda _: True)
        elif signal == 'bar':
            monkeypatch.setattr(wind, 'enemy_bars', lambda _: [object()])
        elif signal == 'combo':
            ui.is_combo.return_value = True
        elif signal == 'fight':
            ui.is_field_combat.return_value = True
        elif signal == 'height':
            ui.nav_height_here.return_value += 6.
        elif signal == 'lost':
            ui.minimap.update.return_value = _fix(None)

    ui._aim_at_puzzle_target.side_effect = aim
    assert wind.start_trail(ui, spec, starter) in (SKIP, FAILED)
    ui._aim_at_puzzle_target.assert_called_once()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('reason', ['weak', 'overlay', 'wrong_row', 'no_follower', 'too_far', 'one_frame', 'silent'])
def test_t06_pl10113_no_unconfirmed_start_or_second_throw(monkeypatch, reason):
    ui, spec, starter = _entry(10113)
    replies = [None]
    if reason == 'weak':
        ui.minimap.update.return_value.similarity = .4
    elif reason == 'too_far':
        ui.minimap.update.return_value = _fix((289., -319.))
    elif reason == 'overlay':
        ui.appear.side_effect = lambda a, **kw: a == wind.POPUP_CONFIRM
    elif reason == 'no_follower':
        ui.follower_set.return_value = False
    elif reason == 'wrong_row':
        replies = [('调查详情', 'unknown')]
    elif reason == 'one_frame':
        replies = [('调查', 'unconfirmed'), None]
    sequence = iter(replies * 25)
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: next(sequence))
    assert wind.start_trail(ui, spec, starter) in (SKIP, FAILED)
    if reason == 'silent':
        ui.device.click.assert_called_once_with(wind.FIGHT_KIBO)
    else:
        ui.device.click.assert_not_called()


def test_t06_pl10191_rejects_stronghold_before_or_during_the_trail():
    ui, spec, starter = _entry(10191)
    ui._mg_is_challenge_hud.return_value = True
    ui.appear.side_effect = lambda asset, **kw: asset == wind.MG_STRONGHOLD_TREASURE
    assert wind.start_trail(ui, spec, starter) == SKIP
    assert not wind.wait_started(ui, spec, spec.pos)
    assert not wind._sprint(ui, wind.flowers(spec), Timer(10).start())
    assert wind._reward(ui, spec) == FAILED
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui.joystick.__enter__.return_value.steer.assert_not_called()


def test_t06_pl10113_interpolates_short_legs_in_order_only():
    path = wind.flowers(minigame_spec(10113))
    assert wind._crossings(path[0][:2], path[2][:2], path, 1) == 3
    assert wind._crossings(None, path[2][:2], path, 1) == 1
    assert wind._crossings(path[2][:2], path[0][:2], path, 1) == 2
    assert wind._crossings((0., 0.), (13., 0.), [(6., 0., 0.), (10., 0., 0.)], 0) == 0


@pytest.mark.parametrize('pl', [10113, 10114, 10191, 20215, 20219])
@pytest.mark.parametrize('dt,lag', [(.4, .1), (.55, .34), (.7, .34), (.85, .34)])
def test_t06_corners_with_delayed_controls_cross_the_actual_flowers(clock, pl, dt, lag):
    # Integrate the old and new joystick inputs separately. A straight
    # interpolation between screenshots cuts the corner on 10113 and 10191.
    spec = minigame_spec(pl)
    path = wind.flowers(spec)
    if pl == 20215:
        path = path[:5]  # The sixth flower is across a cliff, outside this walking segment.
    ui = _ui()
    stick = ui.joystick.__enter__.return_value
    here = spec.object_world_pos(spec.objects_by_tag('qikbo')[0])[:2]
    score = 0
    heading = None

    def steer(angle, run):
        nonlocal heading
        assert run
        heading = math.radians(angle)

    def release():
        nonlocal heading
        heading = None

    def move(angle, duration):
        nonlocal here, score
        if angle is None:
            return
        distance = duration * 5.8
        steps = math.ceil(distance / .15)
        for _ in range(steps):
            here = (here[0] + distance * math.sin(angle) / steps, here[1] + distance * math.cos(angle) / steps)
            if score < len(path) and math.dist(here, path[score][:2]) <= 1.45:
                score += 1

    def frames(**kw):
        last = None
        for _ in range(220):
            move(last, lag)
            move(heading, dt - lag)
            last = heading
            clock.tick(dt)
            yield

    ui.loop.side_effect = frames
    stick.steer.side_effect = steer
    stick.release.side_effect = release
    ui.minimap.update.side_effect = lambda *a, **k: _fix(here)
    assert wind._sprint(ui, path, Timer(100.).start())
    assert score == len(path)
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('elapsed,previous', [(0., (0., 0.)), (2., (0., 0.)), (.3, (20., 0.)), (.7, None)])
def test_t06_a_stale_or_impossible_stride_never_steers_ahead(elapsed, previous):
    assert wind._running_aim(previous, (4., 0.), (5., 5., 100.), elapsed) is None


def test_t06_global_fix_never_confirms_arrival_or_authorizes_an_input():
    ui = _ui()
    fix = _fix((3., 0.))
    fix.local = False
    ui.minimap.update.return_value = fix
    assert not wind._sprint(ui, [(3., 0., 100.)], Timer(10.).start())
    ui.joystick.__enter__.return_value.steer.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('wrong', ['elevation', 'position', 'unknown'])
def test_t06_pl20215_landing_must_be_verified_before_the_upper_trail(monkeypatch, wrong):
    ui = _ui()
    spec = minigame_spec(20215)
    path = wind.flowers(spec)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui._mg_move_to.return_value = True
    ui.minimap.update.return_value = _fix(None if wrong == 'unknown' else path[4 if wrong == 'position' else 5][:2])
    ui.nav_height_here.return_value = path[4 if wrong == 'elevation' else 5][2]
    completed = []
    monkeypatch.setattr(wind, '_sprint', lambda ui, pts, budget: completed.append(list(pts)) or True)
    assert wind.run_trail(ui, spec, spec.pos, path) == FAILED
    assert completed == [path[:5]]
    ui.interact_until_gone.assert_not_called()
