"""T29 guards hovering without attacking: provoke only the challenge's own group, under the coordinator's checks."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import camps, challenge_plates, stronghold_edge
from tasks.explore.minigames import stronghold_provoke as provoke
from tasks.explore.minigames.challenge_plates import challenge_gate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP

# PL11024 12-15 03:02 watch frame: at (390.9, -131.1), camera 41°, the 火烈鹰's bar at (801, 47), 56°.
HERE, CAMERA = (390.9, -131.1), 41.
HOVER = EnemyBar(783, 46, 36, 3)


@pytest.fixture(autouse=True)
def cn(monkeypatch):
    monkeypatch.setattr(stronghold_edge, 'game_lang', lambda: 'cn')


def _fix(position=HERE, camera=CAMERA):
    return SimpleNamespace(position=position, camera=camera, local=True, plane=100000, similarity=.95, inlier=.7)


def test_line_of_sight_through_the_patrol_area_of_a_near_spawn():
    spawns = [minigame_spec(11024).object_world_pos(o) for o in minigame_spec(11024).objects_by_tag('monster')]
    # The bird hovered at 56° while its spawn, 5.5 m away, lay at 331°.
    assert provoke.own_bar(_fix(), [HOVER], spawns) == HOVER
    # Looking away from both spawns, or from beyond 20 m of them, is no target.
    assert provoke.own_bar(_fix(camera=CAMERA + 180.), [HOVER], spawns) is None
    assert provoke.own_bar(_fix(position=(420., -131.1)), [HOVER], spawns) is None
    assert provoke.ray_gap((0., 0.), 0., 0., (0., -2.)) == float('inf')


def test_the_line_of_sight_begins_at_the_camera_behind_her():
    # 10 m ahead of her and 8 m to the right, the camera sees it 5 m further: at 28 degrees, not at 39
    assert provoke.ray_gap((0., 0.), 0., 28.07, (8., 10.)) == pytest.approx(0., abs=.01)
    assert provoke.ray_gap((0., 0.), 0., 38.66, (8., 10.)) == pytest.approx(3.12, abs=.01)
    # Whichever way she looks
    assert provoke.ray_gap((50., -20.), 90., 118.07, (60., -28.)) == pytest.approx(0., abs=.01)


def _session(monkeypatch, *, state=(0, 0), verdict='clear', bars=(HOVER,), levels=(23,), special=None):
    spec = minigame_spec(11024)
    ui = SimpleNamespace(device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)))
    ui.is_in_main = lambda: True
    ui.appear = lambda *a, **k: False
    ui.field_special_kibo = lambda: special
    ui.field_kibo_plates = lambda: [object()] if verdict == 'pause' else []
    ui.minimap = SimpleNamespace(update=lambda *a, **k: _fix())
    ui.camera_set = Mock(return_value=True)
    monkeypatch.setattr(camps, '_close_plate', lambda image: False)
    monkeypatch.setattr(provoke, 'enemy_bars', lambda image: list(bars))
    from tasks.explore.minigames import camp_labels

    labels = [camp_labels.Label(level, '', 780, 30, 14) for level in levels]
    monkeypatch.setattr(camp_labels, 'read_labels', lambda image: labels)
    monkeypatch.setattr(challenge_plates, 'read_labels', lambda image, area=None: [])
    bout = Mock(return_value='win')
    monkeypatch.setattr(stronghold_edge, 'guard_bout', bout)

    def frames(**kw):
        for i in range(8):
            ui.device.image = np.full((720, 1280, 3), i, np.uint8)
            yield i

    ui.loop = frames
    return ui, spec, bout


def _run(ui, spec, state=(0, 0)):
    import time

    with challenge_gate(ui, spec):
        return provoke.provoke_hovering(ui, spec, lambda: state, time.monotonic() + 120.)


def test_confirmed_objective_own_bar_one_level_and_no_other_kibo_provoke_one_bout(monkeypatch):
    ui, spec, bout = _session(monkeypatch)
    assert _run(ui, spec) == 'fought'
    bout.assert_called_once()
    assert bout.call_args.kwargs == {'timeout': pytest.approx(provoke.BOUT_SECONDS, abs=1.), 'provoke': True}
    # Faced the bar before the lock-on.
    assert ui.camera_set.call_args.args[0] == pytest.approx(provoke.bar_bearing(CAMERA, HOVER))


@pytest.mark.parametrize('case', ['hud', 'cleared', 'other_kibo', 'levels', 'no_bar'])
def test_any_unmet_check_is_no_provoke(monkeypatch, case):
    ui, spec, bout = _session(monkeypatch, verdict='pause' if case == 'other_kibo' else 'clear',
                              bars=() if case == 'no_bar' else (HOVER,), levels=(23, 31) if case == 'levels' else (23,))
    state = None if case == 'hud' else (2, 0) if case == 'cleared' else (0, 0)
    assert _run(ui, spec, state) == FAILED
    bout.assert_not_called()
    # Unread: face the nearest spawn and read again, twice at most.
    if case == 'no_bar':
        assert ui.camera_set.call_count == provoke.TURNS


def test_a_special_kibo_stops_before_any_input(monkeypatch):
    ui, spec, bout = _session(monkeypatch, special=('special_kibo', 1., 2., 0))
    assert _run(ui, spec) == SKIP
    bout.assert_not_called()
    ui.camera_set.assert_not_called()


@pytest.mark.parametrize('result,outcome', [
    ('avoid', SKIP), ('shiny', SKIP), ('retreat', FAILED), ('timeout', 'fought')])
def test_a_special_kibo_or_another_kibo_during_the_bout_ends_it(monkeypatch, result, outcome):
    # FieldCombat checks field_special_kibo() every look and leaves ('avoid', 'shiny') next to a kept plate.
    ui, spec, bout = _session(monkeypatch)
    bout.return_value = result
    assert _run(ui, spec) == outcome


def test_guard_bout_provokes_only_on_the_fenced_sites(monkeypatch):
    ui = SimpleNamespace(field_fight=Mock(return_value='win'))
    other = minigame_spec(11018)
    assert stronghold_edge.guard_bout(ui, other, 10., provoke=True) == FAILED
    ui.field_fight.assert_not_called()


def test_a_special_kibo_during_the_provoked_bout_ends_it_at_once(monkeypatch):
    from tasks.combat.field import FieldWorldGuard
    from tasks.explore.minigames.camp_boundary import PursuitStopped
    from tasks.explore.minigames.runner import WorldMinigames

    ui = WorldMinigames.__new__(WorldMinigames)
    ui.control_release = Mock()
    special = ('special_kibo', 1., 2., 0)
    monkeypatch.setattr(FieldWorldGuard, 'field_special_kibo', lambda self: special)
    # Outside a provoked bout FieldCombat keeps its own steps away.
    assert ui.field_special_kibo() == special
    ui._mg_provoked = True
    with pytest.raises(PursuitStopped) as stop:
        ui.field_special_kibo()
    assert stop.value.result == 'avoid'
    ui.control_release.assert_called_once()


def _sweep(monkeypatch, *, tags=(), bars=(), special=None, verdict='clear', combat_at=None, state=(0, 0)):
    from tasks.explore.minigames import camp_labels

    spec = minigame_spec(11020)
    spawn = spec.object_world_pos(spec.objects_by_tag('monster')[0])
    here = (spawn[0], spawn[1] - 6.)
    ui = SimpleNamespace(device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), screenshot=Mock()))
    ui.steps = 0
    ui.is_in_main = lambda: True
    ui.appear = lambda *a, **k: False
    ui.field_special_kibo = lambda: special
    ui.field_kibo_plates = lambda: [object()] if verdict == 'pause' else []
    ui.is_combo = lambda: combat_at is not None and ui.steps >= combat_at
    ui.is_field_combat = lambda: False
    from tasks.map.resource.resource import bearing

    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=here, camera=bearing(here, spawn), local=True, plane=spec.plane, similarity=.95, inlier=.7))
    ui.camera_set = Mock(return_value=True)

    def turn(degrees):
        ui.steps += 1

    ui.joystick = SimpleNamespace(camera_turn=Mock(side_effect=turn))
    ui._mg_settle = Mock()
    ui.field_fight = Mock(return_value='win')
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(provoke, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    ui._mg_settle.side_effect = lambda s: setattr(clock, 'now', clock.now + 6.)
    monkeypatch.setattr(camps, '_close_plate', lambda image: False)
    # The tag or bar shows after two steps of the sweep
    monkeypatch.setattr(camp_labels, 'read_labels', lambda image: list(tags) if ui.steps >= 2 else [])
    monkeypatch.setattr(challenge_plates, 'read_labels', lambda image, area=None: [])
    monkeypatch.setattr(provoke, 'enemy_bars', lambda image: list(bars) if ui.steps >= 2 else [])
    return ui, spec, state


def _sweep_run(ui, spec, state):
    with challenge_gate(ui, spec) as gate:
        gate.hud(True)
        gate.hud(True)
        return provoke.sweep_for_group(ui, spec, lambda: state, 1000.)


def test_11020_sweep_finds_the_group_by_its_tag_and_provokes_one_bout(monkeypatch):
    from tasks.explore.minigames.camp_labels import Label

    ui, spec, state = _sweep(monkeypatch, tags=[Label(13, '焰火雀', 600, 200, 18)])
    assert _sweep_run(ui, spec, state) == 'fought'
    assert ui.joystick.camera_turn.call_count == 2
    assert ui.joystick.camera_turn.call_args.args[0] == provoke.SWEEP_STEP
    ui.field_fight.assert_called_once_with(provoke=True, timeout=pytest.approx(provoke.BOUT_SECONDS, abs=13.),
                                           shiny_action='abort')


def test_11020_sweep_finds_a_bar_in_the_spawn_corridor(monkeypatch):
    ui, spec, state = _sweep(monkeypatch, bars=[EnemyBar(620, 200, 60, 4)])
    assert _sweep_run(ui, spec, state) == 'fought'
    ui.field_fight.assert_called_once()


@pytest.mark.parametrize('case', ['nothing', 'other_kibo', 'finished', 'other_name'])
def test_11020_sweep_without_a_verified_guard_fails_after_40s(monkeypatch, case):
    from tasks.explore.minigames.camp_labels import Label

    tags = [Label(31, '小夜蝠', 600, 200, 18)] if case == 'other_name' else []
    ui, spec, state = _sweep(monkeypatch, tags=tags, verdict='pause' if case == 'other_kibo' else 'clear',
                             state=(1, 0) if case == 'finished' else (0, 0))
    assert _sweep_run(ui, spec, state) == FAILED
    ui.field_fight.assert_not_called()
    # 40 s of 60° steps
    assert ui.joystick.camera_turn.call_count == round(provoke.SWEEP_SECONDS / 6.)


def test_11020_sweep_hands_an_attack_to_the_objective_loop_and_stops_on_special(monkeypatch):
    ui, spec, state = _sweep(monkeypatch, combat_at=1)
    assert _sweep_run(ui, spec, state) == 'engaged'
    ui.field_fight.assert_not_called()
    ui, spec, state = _sweep(monkeypatch, special=('special_kibo', 1., 2., 0))
    assert _sweep_run(ui, spec, state) == SKIP
    ui.joystick.camera_turn.assert_not_called()
