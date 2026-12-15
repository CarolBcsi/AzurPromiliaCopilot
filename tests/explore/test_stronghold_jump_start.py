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
