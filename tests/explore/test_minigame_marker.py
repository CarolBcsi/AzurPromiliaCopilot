"""Use only masked minimap icons from a verified transition and a second terrain."""
from dataclasses import replace

import numpy as np
import pytest

from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
from module.base.button import get_button
from tasks.explore.minigames import marker
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult


def _image(checked=True, centre=(129, 91), version=0):
    frame = np.full((720, 1280, 3), (82, 124, 98), np.uint8)
    x, y = centre
    asset = MG_MARKER_COMPLETE if checked else MG_MARKER_PENDING
    frame[y - 10:y + 11, x - 8:x + 9] = get_button(asset).templates[version].image
    return frame


def _fix(position=(128.4, 575.8), plane=100000):
    return MinimapResult(plane=plane, position=position, similarity=.902, inlier=.73, local=True)


def test_10179_tent_remains_but_the_tick_changes_at_the_verified_chest_open():
    spec = minigame_spec(10179)
    reader = marker.MarkerConfirmation(spec)
    # 06:50:05.358 — the same tent at (129,91) in four consecutive frames.
    assert reader.observe(_image(False), _fix()) is None
    assert reader.observe(_image(False), _fix()) is False
    assert reader.observe(_image(), _fix((128.5, 575.8))) is None
    assert reader.observe(_image(), _fix((128.5, 575.8))) is True


@pytest.mark.parametrize('pl, position, centre', [
    (20066, (352.58, 938.13), (138, 94)), (20314, (53.16, 1140.46), (151, 123)),
])
def test_101000_projected_tent_never_uses_an_adjacent_completed_challenge(pl, position, centre):
    spec = minigame_spec(pl)
    fix = _fix(position, 101000)
    image = _image(True, centre, 1)
    assert marker.completed_marker(image, fix, spec) is True
    neighbour = _image(True, (143, 104), 1)
    assert marker.completed_marker(neighbour, fix, spec) is None
    # No HUD check can turn a regional star icon into a gold chest claim.
    assert marker.completed_marker(image, fix, replace(spec, scores=(1, 2, 3))) is None


@pytest.mark.parametrize('bad', [
    {'local': False}, {'position': None}, {'plane': 101000}, {'similarity': .67}, {'inlier': .41},
    {'position': (125.89, 591.42)}, {'position': (125.89, 532.)}, {'position': (128.4, float('nan'))},
])
def test_missing_wrong_plane_or_occluded_fix_resets_confirmation(bad):
    reader = marker.MarkerConfirmation(minigame_spec(10179))
    assert reader.observe(_image(), _fix()) is None
    assert reader.observe(_image(), replace(_fix(), **bad)) is None
    assert reader.observe(_image(), _fix()) is None


def test_20314_fris_lookout_requires_its_own_green_tick_over_the_road():
    reader = marker.MarkerConfirmation(minigame_spec(20314))
    fix = _fix((52.48, 1140.51), 101000)
    adjacent = _image(True, (143, 104), 2)
    assert reader.observe(adjacent, fix) is None
    expected = _image(True, (151, 123), 2)
    assert reader.observe(expected, fix) is None
    assert reader.observe(expected, fix) is True
    unchecked = _image(False, (151, 123))
    assert reader.observe(unchecked, fix) is None
    assert reader.observe(unchecked, fix) is False


def test_two_fresh_matches_after_a_move_are_required():
    reader = marker.MarkerConfirmation(minigame_spec(10179))
    assert reader.observe(_image(), _fix()) is None
    assert reader.observe(_image(), _fix((128.95, 575.8))) is None
    assert reader.observe(_image(), _fix((128.96, 575.8))) is True


@pytest.mark.parametrize('issue', ['fog', 'blank', 'tick_only', 'grayscale', 'covered', 'green_patch', 'bad_shape'])
def test_absent_or_damaged_tent_never_establishes_a_verdict(issue):
    image = _image()
    face = image[81:102, 121:138]
    if issue == 'fog':
        face[:10] = 0
    elif issue == 'blank':
        face[:] = 115
    elif issue == 'tick_only':
        face[:12] = 115
    elif issue == 'grayscale':
        face[:] = face.mean(axis=2, keepdims=True)
    elif issue == 'covered':
        face[12:, 9:] = (233, 178, 59)
    elif issue == 'green_patch':
        face[12:, 9:] = (80, 177, 115)
    elif issue == 'bad_shape':
        image = image[:180]
    assert marker.completed_marker(image, _fix(), minigame_spec(10179)) is None


def test_non_cn_unverified_layout_remains_unknown(monkeypatch):
    monkeypatch.setattr(marker, 'game_lang', lambda: 'jp')
    assert marker.completed_marker(_image(), _fix(), minigame_spec(10179)) is None
