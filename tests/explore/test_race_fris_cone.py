"""PL20041 at 01:30:36–40. The distant ring alternated between two yaw readings."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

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
    monkeypatch.setattr(race_fris_cone, 'game_lang', lambda: 'cn')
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


@pytest.mark.parametrize('point, yaw, facing, inner, expected', [
    ((50.72, 1245.88), 141.2, 92., (93.7, 94.2), 93.95),
    ((50.74, 1245.89), 139.6, 91., (94.7, 93.8), 94.25),
    ((51.69, 1246.59), 137.8, 61., (93.8, 95.), 94.4),
])
def test_20041_rechecks_two_rings_even_when_the_arrow_has_turned(
        monkeypatch, start, point, yaw, facing, inner, expected):
    ui, course = start
    guide = race_fris_cone.FrisLaunch.for_course(course, took_off=False)
    fix = MinimapResult(position=point, camera=yaw, plane=101000, local=True, rotation=facing,
                        similarity=.97, inlier=.57)
    bands = _sample(monkeypatch, ui, fix, inner)
    assert guide.camera(ui, fix) == pytest.approx(expected)
    assert bands == [(14, 30), (31, 45)]
    assert fix.camera == yaw and ui.minimap.CONE_RADIUS == (14, 56)
    ui.device.click.assert_not_called()
    ui.joystick.steer.assert_not_called()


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


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'changed', 'manual', 'plane', 'global', 'weak', 'before', 'after', 'side', 'normal',
    'turn', 'popup', 'combat', 'mount', 'down', 'up', 'locked', 'no_hud', 'lost', 'missing', 'disagree',
    'wrong_axis', 'border', 'drift', 'poor_match', 'different_map',
])
def test_20041_never_replaces_yaw_without_agreeing_evidence(monkeypatch, start, bad):
    ui, course = start
    if bad == 'jp':
        monkeypatch.setattr(race_fris_cone, 'game_lang', lambda: 'jp')
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10041))
    if bad == 'changed':
        course = replace(course, gold=12)
    guide = race_fris_cone.FrisLaunch.for_course(course, took_off=bad == 'manual')
    if bad in ('jp', 'other', 'changed', 'manual'):
        assert guide is None
        return
    yaw = {'normal': 94.8, 'turn': 177., 'lost': None}.get(bad, 139.6)
    here = {'before': course.start[:2], 'after': (57.37, 1248.33), 'side': (50.74, 1248.32)}.get(bad, (50.74, 1245.89))
    fix = MinimapResult(position=here, camera=yaw, plane=100000 if bad == 'plane' else 101000,
                        local=bad != 'global', rotation=91., similarity=.97, inlier=.33 if bad == 'weak' else .57)
    inner = {'missing': (93., None), 'disagree': (94., 135.), 'wrong_axis': (120., 121.)}.get(bad, (94., 95.))
    _sample(monkeypatch, ui, fix, inner)
    if bad == 'border':
        ui.minimap.map.world_to_image = lambda *a: (10., 10.)
    if bad == 'drift':
        ui.minimap.result = replace(fix, position=(here[0] + .55, here[1]))
    if bad == 'poor_match':
        fix.similarity = .67
    if bad == 'different_map':
        ui.minimap.plane = 100000
    ui.is_mounted.side_effect = lambda: bad != 'mount'
    ui.is_flying.return_value = bad != 'down'
    ui.is_fly_up_visible.return_value = bad != 'up'
    ui.is_fly_up_locked.return_value = bad == 'locked'
    ui.appear.return_value = bad == 'popup'
    ui._mg_is_challenge_hud.return_value = bad != 'no_hud'
    ui.is_field_combat.return_value = bad == 'combat'
    assert guide.camera(ui, fix) == yaw
    assert ui.minimap.CONE_RADIUS == (14, 56)
    ui.device.click.assert_not_called()


def test_20041_first_input_follows_the_inner_cone_without_claiming_a_pickup(monkeypatch, clock, start):
    ui, course = start
    fix = MinimapResult(position=(50.74, 1245.89), camera=139.6, rotation=91., plane=101000,
                        local=True, similarity=.97, inlier=.57)
    monkeypatch.setattr(ui.minimap, 'update', lambda *args, **kwargs: fix)
    monkeypatch.setattr(race_fris_cone, '_inner_cone', lambda *args: 94.25)
    counter = Mock(return_value=0)
    monkeypatch.setattr(race, '_score', counter)
    ui.loop.side_effect = lambda **kwargs: range(1)
    stick = ui.joystick.__enter__.return_value
    assert not race._race(ui, course, Timer(course.limit).start())
    assert stick.camera == pytest.approx(91.25)
    assert abs(stick.steer.call_args.args[0] - stick.camera) < 1.
    counter.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.joystick.__exit__.assert_called_once()
