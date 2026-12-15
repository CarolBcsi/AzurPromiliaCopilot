"""PL11020: after the group is cleared away from the jump start, walk there before the verified nest jump."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import stronghold_return as ret
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


def _ui(position):
    ui = SimpleNamespace(device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)))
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
    ((140., -359.), False),
])
def test_walk_to_the_jump_start_first(position, walks):
    ui, fix = _ui(position)
    after = ret._to_start(ui, minigame_spec(11020), fix)
    assert ui._mg_move_to.called is walks
    if walks:
        plane, target = ui._mg_move_to.call_args.args
        assert plane == 100000 and target[:2] == ret.START and target[2] == pytest.approx(target[2])
        assert ui._mg_move_to.call_args.kwargs == {'threshold': .4, 'speed': 'walk', 'allow_fly': False,
                                                   'timeout': 10.}
        assert after.position == ret.START
    else:
        assert after is fix


def test_a_walk_that_settles_just_short_of_the_start_takes_one_more_short_walk():
    # 11:53:48: the walk ended at (122.87, -363.9) but the settled fix was not within .45 m of START.
    ui, fix = _ui((125.6, -359.01))
    fixes = iter([SimpleNamespace(position=(ret.START[0] + .8, ret.START[1]), plane=100000, local=True),
                  SimpleNamespace(position=ret.START, plane=100000, local=True)])
    ui.minimap = SimpleNamespace(update=lambda *a, **k: next(fixes))
    after = ret._to_start(ui, minigame_spec(11020), fix)
    assert after.position == ret.START
    assert [c.kwargs['threshold'] for c in ui._mg_move_to.call_args_list] == [.4, .3]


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
