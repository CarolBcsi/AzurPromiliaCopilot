"""T06 short flower segments, terrain breaks and evidence of the finish chest."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import wind_chime as wind
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED


def _ui():
    ui = MagicMock()
    ui.is_in_main.return_value = True
    ui.is_field_combat.return_value = False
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
