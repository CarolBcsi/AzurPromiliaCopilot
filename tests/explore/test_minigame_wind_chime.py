"""T06 short flower segments, terrain breaks and evidence of the finish chest."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import numpy as np
import pytest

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
    ui.field_cast_held.return_value = ''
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


def test_t06_pl20215_failed_climb_must_not_advance_to_the_reward(monkeypatch):
    ui = _ui()
    spec = minigame_spec(20215)
    path = wind.flowers(spec)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui._mg_move_to.return_value = False
    batches = []
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: True)
    monkeypatch.setattr(wind, '_run', lambda ui, spec, pts: batches.append(list(pts)) or True)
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
    # PL10113 12-15 06:37: a far plate up the meadow is not in the throw's way.
    ui.field_kibo_plates.return_value = ['wild']
    assert wind.safe_sprite_action(ui, start)
    ui.field_kibo_plates.return_value = []
    wind._close_plate, close = (lambda _: True), wind._close_plate
    try:
        assert not wind.safe_sprite_action(ui, start)
    finally:
        wind._close_plate = close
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


def test_t06_pl10114_only_one_throw_then_recheck_the_prompt(monkeypatch):
    ui, spec, starter = _entry(10114)
    ui.minimap.update.return_value = _fix((7.28, 714.41))
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda *a, **k: ('调查', 'sign') if ui.device.click.called else None)
    assert wind.start_trail(ui, spec, starter) is True
    assert [a.args[0] for a in ui.device.click.call_args_list] == [wind.FIGHT_KIBO, 'sign']
    ui.follower_set.assert_called_once_with(True)
    ui._aim_at_puzzle_target.assert_called_once()


@pytest.mark.parametrize('signal', ['special', 'enlarged', 'combo', 'fight', 'bar', 'height', 'lost'])
def test_t06_guard_between_aim_and_throw(monkeypatch, signal):
    ui, spec, starter = _entry(10191)
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: None)

    def aim(_):
        if signal == 'special':
            ui.field_special_kibo.return_value = ('rare',)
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
def test_t06_no_unconfirmed_start_or_second_throw(monkeypatch, reason):
    ui, spec, starter = _entry(20215)
    replies = [None]
    if reason == 'weak':
        ui.minimap.update.return_value.similarity = .4
    elif reason == 'too_far':
        ui.minimap.update.return_value = _fix((1116., 1240.))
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


@pytest.mark.parametrize('tick, expected', [(True, DONE), (None, SKIP)])
def test_t06_pl10113_without_a_sprite_reads_the_radar_tick_and_never_throws(monkeypatch, tick, expected):
    from tasks.explore.minigames import wind_contact

    ui, spec, starter = _entry(10113)
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: None)
    monkeypatch.setattr(wind_contact, 'read_lower_tick', lambda ui_: tick)
    assert wind.start_trail(ui, spec, starter) == expected
    assert ui._mg_move_to.call_args.args[1] == (293.54, -338.08, 144.73)
    ui.device.click.assert_not_called()
    ui.follower_set.assert_not_called()


def test_t06_pl10113_an_open_tent_is_played_as_every_other_board(monkeypatch):
    from tasks.explore.minigames import wind_contact

    ui, spec, starter = _entry(10113)
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda *a, **k: ('调查', 'sign') if ui.device.click.called else None)
    monkeypatch.setattr(wind_contact, 'read_lower_tick', lambda ui_: False)
    assert wind.start_trail(ui, spec, starter) is True
    # 22.4 m back: a walk of 1.3 m/s would run out of time 7 m before the sign
    back = ui._mg_move_to.call_args
    assert back.args[1] == spec.object_world_pos(starter)
    assert back.kwargs.get('speed') != 'walk' and back.kwargs['timeout'] >= 12.
    assert [a.args[0] for a in ui.device.click.call_args_list] == [wind.FIGHT_KIBO, 'sign']


def test_t06_pl10191_the_nest_header_does_not_block_the_sign(monkeypatch):
    # The 10191 sign is inside the 11025 nest; its header may stay up after the guards' fight.
    ui, spec, starter = _entry(10191)
    ui._mg_is_challenge_hud.return_value = True
    ui.appear.side_effect = lambda asset, **kw: asset == wind.MG_STRONGHOLD_TREASURE
    reads = iter([('调查', 'one'), ('调查', 'two')])
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: next(reads))
    assert wind.start_trail(ui, spec, starter) is True
    ui.device.click.assert_called_once_with('two')


def test_t06_no_throw_beside_a_plate_that_may_be_a_special_one(monkeypatch):
    ui, spec, starter = _entry(20215)
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: None)
    ui.field_cast_held.return_value = 'word'
    assert wind.start_trail(ui, spec, starter) == SKIP
    ui.device.click.assert_not_called()
    # Asked right before the throw, she stands and faces the sprite by then
    assert ui.mock_calls.index(call.field_cast_held()) > ui.mock_calls.index(
        next(row for row in ui.mock_calls if row[0] == '_aim_at_puzzle_target'))


def test_t06_an_attack_after_the_tap_is_reported_as_a_fight():
    # PL10191 13:09:37 (12-16): a nest guard attacked right after the tap.
    ui = _ui()
    ui.is_field_combat.return_value = True
    spec = minigame_spec(10191)
    assert wind.accepted(ui, spec) == 'fight'
    assert wind.run_trail(ui, spec, spec.pos, wind.flowers(spec)) == 'fight'
    ui._mg_sprint_batch.assert_not_called()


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
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: True)
    monkeypatch.setattr(wind, '_run', lambda ui, spec, pts: completed.append(list(pts)) or True)
    assert wind.run_trail(ui, spec, spec.pos, path) == FAILED
    assert completed == [path[:5]]
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('rows, expected, taps', [
    # 20219 12-15 06:42:55: the tent and the row went away at once, the sprite flew to the flowers.
    ([None, None], True, 0),
    ([('调查', 'sign'), None, None], True, 0),
    ([('调查', 'sign')] * 8, False, 1),
])
def test_t06_the_tap_is_taken_when_the_row_goes_away(monkeypatch, clock, rows, expected, taps):
    ui = _ui()
    ui._mg_is_challenge_hud.return_value = False
    spec = minigame_spec(20219)
    reads = iter(rows + [rows[-1]] * 30)

    def frames(**kw):
        for _ in range(len(rows)):
            clock.tick(.8)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: next(reads))
    assert wind.accepted(ui, spec) is expected
    assert ui.device.click.call_count == taps


@pytest.mark.parametrize('pl, direct, walked', [
    (10113, [], []),
    # The board of 10191 ends .6 m past its farthest flower, that of 10108 .5 m and of 20215 1.6 m
    (10191, [], list(range(2, 13))), (10108, [2], [6, 7]),
    # The last flower is run at: nothing is left to be lost after it
    (20013, [5, 6, 9], []), (20221, [], []),
    # 10114: 8-11 on the rock top without mesh, 9->12 through shallow water, 15 on the tree root.
    # 20219: the short wades to flowers 1 and 10.
    (10114, [8, 9, 10, 11, 12, 15], []), (20219, [1, 10], []),
])
def test_t06_runs_every_flower_in_board_order_then_opens_the_chest(monkeypatch, pl, direct, walked):
    ui = _ui()
    spec = minigame_spec(pl)
    path = wind.flowers(spec)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui.map_mount = True
    visited, straight, slow = [], [], []

    def sprint(plane, batch, timeout):
        assert ui.map_mount is False and plane == spec.plane
        visited.extend(p for p, _ in batch)
        return True

    def run_at(_, pos, timeout=8.):
        visited.append(pos)
        straight.append(path.index(pos) + 1)
        return True

    def move_to(plane, pos, **kwargs):
        assert ui.map_mount is False and plane == spec.plane
        assert kwargs['speed'] == 'walk' and not kwargs['allow_fly']
        visited.append(pos)
        slow.append(path.index(pos) + 1)
        return True

    ui._mg_sprint_batch.side_effect = sprint
    ui._mg_move_to.side_effect = move_to
    ui.minimap.update.return_value = _fix(path[0][:2])
    monkeypatch.setattr(wind, '_direct', run_at)
    hops = []
    monkeypatch.setattr(wind, '_hop_at', lambda ui, pos: hops.append(path.index(pos) + 1) or True)
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: True)
    monkeypatch.setattr(wind, '_reward', lambda ui, spec: DONE)
    assert wind.run_trail(ui, spec, spec.object_world_pos(spec.objects_by_tag('qikbo')[0]), path) == DONE
    assert visited == path
    assert straight == direct
    assert slow == walked
    # Only the one up the trunk, JP 01-01 12:52:43
    assert hops == [15] * (pl == 10114)
    assert ui.map_mount is True


@pytest.mark.parametrize('hits, reached', [(1, True), (3, True), (9, False)])
def test_t06_short_jumps_at_the_flower_up_the_trunk(monkeypatch, hits, reached):
    ui = _ui()
    flower = wind.flowers(minigame_spec(10114))[-1]
    pulses = []

    def pulse(_device, heading, _ms, hop):
        pulses.append((heading, hop))
        if len(pulses) == hits:
            ui.minimap.update.return_value = _fix((flower[0] + .4, flower[1]))

    ui.minimap.update.return_value = _fix((flower[0] + 2., flower[1]))
    monkeypatch.setattr(wind, 'walk_pulse', pulse)
    assert wind._hop_at(ui, flower) is reached
    assert len(pulses) == min(hits, 4) and all(hop for _, hop in pulses)
    ui.is_field_combat.return_value = True
    ui.minimap.update.return_value = _fix((flower[0] + 2., flower[1]))
    assert not wind._hop_at(ui, flower)


def test_t06_every_flower_stands_on_its_board():
    for spec in minigame_specs(types=[6]):
        assert all(math.dist(spec.pos[:2], p[:2]) <= spec.aoi + .1 for p in wind.flowers(spec)), spec.id
    # Every kind has its own, only the flowers ever come near it
    assert all(spec.aoi >= 0 for spec in minigame_specs())


@pytest.mark.parametrize('fighting, expected', [(False, FAILED), (True, 'fight')])
def test_t06_a_flower_not_reached_at_a_walk_ends_the_run(monkeypatch, fighting, expected):
    ui = _ui()
    spec = minigame_spec(10191)
    path = wind.flowers(spec)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui._mg_sprint_batch.return_value = True
    ui._mg_move_to.return_value = False
    ui.is_field_combat.return_value = fighting
    ui.minimap.update.return_value = _fix((path[1][0] + 1.2, path[1][1]))
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: True)
    reward = MagicMock(return_value=DONE)
    monkeypatch.setattr(wind, '_reward', reward)
    assert wind.run_trail(ui, spec, spec.pos, path) == expected
    # 1.2 m from flower 2 counts as having passed it, the next one is out of reach
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == path[1:2 if fighting else 3]
    reward.assert_not_called()


def test_t06_a_board_lost_by_the_old_solver_is_free_again():
    from tasks.map.route.record import RouteRecord
    target = minigame_spec(10191).to_route_target()
    record = RouteRecord(SimpleNamespace(load=lambda: {}, save=lambda d: None))
    for hour in range(3):
        record.failed(target, now=1000. + hour * 7200, tried=True)
    entry = record.entries[target.key]
    assert record.waits_for_solver(target) and not record.available(target, now=1e9)
    entry['solver'] = 1
    assert not record.waits_for_solver(target) and record.available(target, now=1e9)


def test_t06_a_held_up_last_flower_still_looks_for_the_chest(monkeypatch):
    # 10114 13:08:16 (12-16): held up 1.9 m from flower 15 on its rock; the run returned without a look.
    ui = _ui()
    spec = minigame_spec(10114)
    path = wind.flowers(spec)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui._mg_sprint_batch.return_value = True
    ui.minimap.update.return_value = _fix((path[-1][0] + 1.9, path[-1][1]))
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: True)
    monkeypatch.setattr(wind, '_direct', lambda ui, pos, timeout=8.: pos != path[-1])
    monkeypatch.setattr(wind, '_hop_at', lambda ui, pos: False)
    monkeypatch.setattr(wind, '_reward', lambda ui, spec: DONE)
    assert wind.run_trail(ui, spec, spec.pos, path) == DONE
    ui.minimap.update.return_value = _fix((path[-1][0] + 4., path[-1][1]))
    assert wind.run_trail(ui, spec, spec.pos, path) == FAILED


def test_t06_no_run_when_the_tap_was_not_taken(monkeypatch):
    ui = _ui()
    spec = minigame_spec(20215)
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: False)
    assert wind.run_trail(ui, spec, spec.pos, wind.flowers(spec)) == FAILED
    ui._mg_sprint_batch.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_t06_a_fight_during_the_run_is_handed_back_before_the_chest(monkeypatch):
    # PL10191 17:47 (12-16): the 11025 nest engaged past flower 5, the walk ran on and no chest came.
    ui = _ui()
    spec = minigame_spec(10191)
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui._mg_sprint_batch.return_value = True
    monkeypatch.setattr(wind, 'accepted', lambda ui, spec: True)
    reward = MagicMock(return_value=DONE)
    monkeypatch.setattr(wind, '_reward', reward)
    ui.is_field_combat.return_value = True
    assert wind.run_trail(ui, spec, spec.pos, wind.flowers(spec)) == 'fight'
    # Handed back at the first flower walked to, not after the last one
    assert ui._mg_move_to.call_count == 1
    reward.assert_not_called()
