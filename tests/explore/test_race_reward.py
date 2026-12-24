"""The nearest physical chest need not be the one selected by the interaction row."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import rewards
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_challenge_progress import scored_board


@pytest.mark.parametrize('bad', [
    None, 'ambiguous', 'wild', 'layer', 'hud', 'far', 'unknown', 'closed', 'nonlocal', 'blocked',
    'wrong_plane', 'no_prompt', 'jp', 'other_tag',
])
def test_12039_coasted_gold_approach_needs_a_single_verified_chest(monkeypatch, bad):
    from tasks.chest import indicator
    from tasks.explore.minigames import camps
    from tasks.map.route.walk import load_walk

    spec = minigame_spec(12039)
    ui = scored_board(spec)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.position = (414.5, 209.45) if bad == 'far' else (414.86, 209.45)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'nonlocal', similarity=.95, inlier=.8,
        plane=101000 if bad == 'wrong_plane' else 100000)
    ui._mg_move_to = lambda *a, **k: True
    ui._has_nav_context = lambda: True
    ui.is_mounted = ui.is_flying = ui.is_combo = ui.is_auto_fighting = lambda: False
    ui._mg_is_challenge_hud = lambda: bad == 'hud'
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'blocked'
    ui.nav_gate_at = lambda *a: bad == 'closed'
    ui.nav_walk = load_walk
    ui.interact_until_gone = Mock(side_effect=AssertionError)
    monkeypatch.setattr(camps, '_protected', lambda _: bad == 'wild')
    monkeypatch.setattr(rewards, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    if bad == 'layer':
        monkeypatch.setattr('tasks.explore.minigames.cage_route._floor', lambda *args: 202.)
    near = indicator.ChestIndicator((796, 439), 0 if bad == 'unknown' else 1)
    far = indicator.ChestIndicator((1046, 411), 5)
    monkeypatch.setattr(indicator, 'chest_indicators', lambda _: [near, far] + ([near] if bad == 'ambiguous' else []))
    inspect = Mock(return_value=bad != 'no_prompt')
    monkeypatch.setattr(rewards, '_face_isolated_chest', inspect)
    assert rewards.open_reward(ui, spec, 'chest_1' if bad == 'other_tag' else 'chest_2') == (bad is None)
    assert inspect.called == (bad in (None, 'no_prompt'))
    assert ui.chest_count == int(bad is None)
