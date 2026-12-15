"""T29 guards hovering without attacking: provoke only the challenge's own group, under the coordinator's checks."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import camp_roster, camps, challenge_plates, stronghold_edge
from tasks.explore.minigames import stronghold_provoke as provoke
from tasks.explore.minigames.challenge_plates import challenge_gate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP

# PL11024 12-15 03:02 watch frame: at (390.9, -131.1), camera 41°, the 火烈鹰's bar at (801, 47), 56°.
HERE, CAMERA = (390.9, -131.1), 41.
HOVER = EnemyBar(783, 46, 36, 3)


@pytest.fixture(autouse=True)
def cn(monkeypatch):
    monkeypatch.setattr(camp_roster, 'game_lang', lambda: 'cn')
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
    assert provoke.ray_gap((0., 0.), 0., (0., -5.)) == float('inf')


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
    monkeypatch.setattr(challenge_plates, 'read_labels', lambda image: [])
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
