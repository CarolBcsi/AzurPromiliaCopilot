"""PL11020: after the group is cleared away from the jump start, walk there before the verified nest jump."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import stronghold_return as ret
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


def _ui(position):
    image = np.zeros((720, 1280, 3), np.uint8)
    ui = SimpleNamespace(device=SimpleNamespace(image=image, screenshot=lambda: image))
    ui._has_nav_context = lambda: True
    ui.nav_walk = lambda plane=None: load_walk(100000)
    ui._mg_settle = Mock()
    arrived = SimpleNamespace(position=ret.START, plane=100000, local=True)
    ui._mg_move_to = Mock(return_value=True)
    ui.minimap = SimpleNamespace(update=lambda *a, **k: arrived)
    return ui, SimpleNamespace(position=position, plane=100000, local=True)


@pytest.mark.parametrize('position,walks', [
    # 10:24: the fight ended at (125.6, -359.01), 4.8 m from the start; the plain walk stuck 1.8 m under the nest.
    ((125.6, -359.01), True),
    (ret.START, False),
    (ret.SHOULDER, False),
    # Farther than START_FROM: the existing two-stage approach decides.
    ((150., -359.), False),
])
def test_walk_to_the_jump_start_first(position, walks):
    ui, fix = _ui(position)
    after = ret._to_start(ui, minigame_spec(11020), fix)
    assert ui._mg_move_to.called is walks
    if walks:
        plane, target = ui._mg_move_to.call_args.args
        assert plane == 100000 and target[:2] == ret.START and target[2] == pytest.approx(target[2])
        assert ui._mg_move_to.call_args.kwargs == {'threshold': .4, 'speed': 'walk', 'allow_fly': False,
                                                   'timeout': 20.}
        assert after.position == ret.START
    else:
        assert after is fix


def test_a_walk_that_settles_just_short_of_the_start_takes_one_more_short_walk():
    # 11:53:48: the walk ended at (122.87, -363.9) but the settled fix was not within .45 m of START.
    ui, fix = _ui((125.6, -359.01))
    # Three readings per settle: the first walk settles 0.8 m short, the second on START
    short = SimpleNamespace(position=(ret.START[0] + .8, ret.START[1]), plane=100000, local=True)
    at = SimpleNamespace(position=ret.START, plane=100000, local=True)
    fixes = iter([short] * 3 + [at] * 3)
    ui.minimap = SimpleNamespace(update=lambda *a, **k: next(fixes))
    after = ret._to_start(ui, minigame_spec(11020), fix)
    assert after.position == ret.START
    assert [c.kwargs['threshold'] for c in ui._mg_move_to.call_args_list] == [.4, .4]


def test_a_walk_stuck_further_off_the_start_walks_again():
    # 12-16 16:34:27: the walk stuck after 2 s, the settled fix 1.8 m off START, and the plain walk under the branch
    # followed. Walk again from there.
    ui, fix = _ui((124.45, -363.28))
    off = SimpleNamespace(position=(122.86, -361.87), plane=100000, local=True)
    at = SimpleNamespace(position=ret.START, plane=100000, local=True)
    fixes = iter([off] * 3 + [at] * 3)
    ui.minimap = SimpleNamespace(update=lambda *a, **k: next(fixes))
    after = ret._to_start(ui, minigame_spec(11020), fix)
    assert after.position == ret.START
    assert ui._mg_move_to.call_count == 2


def test_the_claim_never_runs_over_the_branch_within_reach_of_the_jump_start(monkeypatch):
    # 11:53:30: the 3 m run to the nest crossed the jump, reached the nest and ran on off the branch.
    from tasks.explore.minigames import stronghold

    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(ret, 'game_lang', lambda: 'cn')
    spec = minigame_spec(11020)
    target = spec.object_world_pos(spec.objects_by_spawner(6040909)[0])
    ui, _ = _ui((128., -368.))
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(
        position=(128., -368.), plane=100000, local=True, similarity=.95, inlier=.7))
    walked = []
    monkeypatch.setattr(ret, 'nest_jump_return', lambda *a: walked.append('jump') or 'skip')
    assert stronghold._claim(ui, spec, target, 1) == 'skip'
    assert walked == ['jump']
    ui._mg_move_to.assert_not_called()


def test_a_single_jittered_fix_does_not_move_the_settled_position():
    # 11:11:32: arrived at (122.81, -363.86), the next fix read (122.72, -364.52).
    ui, fix = _ui((125.6, -359.01))
    readings = iter([(122.81, -363.86), (122.72, -364.52), (122.83, -363.80)])
    ui.minimap = SimpleNamespace(update=lambda *a, **k: SimpleNamespace(position=next(readings), plane=100000,
                                                                        local=True))
    settled = ret._settled_fix(ui)
    assert settled.position == (122.81, -363.86)


def test_a_landing_on_the_nest_without_a_navmesh_floor_is_kept(monkeypatch):
    # 12-19 08:22:17: on the nest 0.9 m from the treasure the navmesh had no floor at (119.37, -358.94).
    fix = SimpleNamespace(position=(119.37, -358.94), plane=100000, local=True, camera=200., similarity=.95,
                          inlier=.7)
    # 09:44:08 after the fight: HP not full, lock-on still shown; neither stops the claim
    ui = SimpleNamespace(device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)),
                         minimap=SimpleNamespace(update=lambda *a, **k: fix), nav_gate_at=lambda *a: False,
                         is_in_main=lambda: True, appear=lambda *a, **k: False, is_mounted=lambda: False,
                         is_flying=lambda: False, hp_ratio=lambda: .7, is_field_locked_on=lambda *a: True)
    monkeypatch.setattr(ret.stronghold, '_combat', lambda ui: False)
    monkeypatch.setattr(ret, '_protected', lambda ui: False)
    monkeypatch.setattr(ret, '_close_plate', lambda image: False)
    assert ret.check_landing(ui) is None
    # Beside the egg it still stops
    fix.position = (118.9, -357.7)
    assert ret.check_landing(ui) == ret.FAILED
