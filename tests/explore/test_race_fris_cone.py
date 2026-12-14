"""PL20118 after the lift: the distant ring disagreed, the two inner rings agree."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_fris_cone
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult, MinimapTracker
from tests.explore.test_minigame_race import _ui


@pytest.fixture
def start(monkeypatch):
    course = race.Course.from_spec(minigame_spec(20041))
    ui = _ui()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_mounted.side_effect = lambda: True
    ui.is_fly_up_visible.return_value = True
    ui.minimap = MinimapTracker()
    ui.minimap.plane = 101000
    ui.minimap.map = SimpleNamespace(screen_to_bearing=lambda v: v, world_to_image=lambda *a: (200., 200.),
                                     image=np.zeros((400, 400, 3), np.uint8))
    return ui, course


def _sample(monkeypatch, ui, fix, pair):
    ui.minimap.result = fix
    monkeypatch.setattr(ui.minimap, '_locate', Mock(side_effect=AssertionError('repeated local search')))
    rings = []

    def direction(self, aligned):
        assert aligned.crop.shape == aligned.patch.shape
        rings.append(self.CONE_RADIUS)
        return {(14, 30): pair[0], (31, 45): pair[1]}[self.CONE_RADIUS]

    monkeypatch.setattr(MinimapTracker, 'update_camera', direction)
    return rings


@pytest.mark.parametrize('outer,expected', [(88.6, 88.95), (87.7, None), (None, None), (float('nan'), None)])
def test_20118_post_lift_uses_disjoint_inner_rings_on_the_original_local_fix(start, monkeypatch, outer, expected):
    ui, _ = start
    fix = MinimapResult(position=(-310.84, 107.26), camera=77.2, plane=101000, local=True, rotation=89.,
                        similarity=.98, inlier=.552)
    ui.minimap.result = fix
    rings = []

    def direction(self, aligned):
        assert aligned.crop.shape == aligned.patch.shape
        rings.append(self.CONE_RADIUS)
        return {(14, 24): 89.3, (25, 33): outer}[self.CONE_RADIUS]

    monkeypatch.setattr(MinimapTracker, 'update_camera', direction)
    heading = race_fris_cone._inner_cone(ui.minimap, ui.device.image, fix, narrow=True)
    assert heading == (None if expected is None else pytest.approx(expected))
    assert rings == [(14, 24), (25, 33)]
    assert fix.camera == 77.2 and ui.minimap.CONE_RADIUS == (14, 56)
