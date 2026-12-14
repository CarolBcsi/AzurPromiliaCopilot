"""Replay the three measured HUD scores at the first PL10270 fire."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.button import get_button
from tasks.explore.minigames import fire_opening as opening
from tasks.explore.minigames.data import minigame_spec, solve_t09_pillar_toggles
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_fire_altar import _altar

BEFORE = (.195, .137, .174)
FADE = (.678, .676, .599)
ACTIVE = (.773, .940, .676)


def _scores(ui, get):
    def appear(button, similarity=.78, **kwargs):
        if button == MG_SUBMAP_CHALLENGE_CHECK:
            return get()[0] >= similarity
        if button == MG_SUBMAP_RESTART:
            return get()[2] >= similarity
        return False

    def white(button, threshold, similarity):
        assert threshold == 215 and button == MG_SUBMAP_CHALLENGE_CHECK
        return get()[1] >= similarity

    ui.appear = appear
    ui.match_white = white


@pytest.mark.parametrize('scores', [BEFORE, FADE, (.70, .947, .676), (.773, .887, .676), (.773, .947, .60), ACTIVE])
def test_fire_header_needs_the_glyph_and_both_labels(scores):
    ui = SimpleNamespace(device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)))
    _scores(ui, lambda: scores)
    assert opening.fire_hud(ui, minigame_spec(10270)) is (scores == ACTIVE)


@pytest.mark.parametrize('bad', ['other', 'jp', 'shape', 'missing', 'changed', None])
def test_only_the_original_cn_seven_bowl_board_uses_the_extra_match(monkeypatch, bad):
    spec = minigame_spec(10270)
    assert [node.idx for node in solve_t09_pillar_toggles(spec)] == [1, 5]
    ui = WorldMinigames.__new__(WorldMinigames)
    frame = np.zeros((720, 1280, 3), np.uint8)
    ui.device = SimpleNamespace(image=frame, stuck_record_add=lambda *a: None)
    for asset in (MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART):
        tile = get_button(asset).templates[0]
        x, y, x2, y2 = tile.area
        frame[y:y2, x:x2] = tile.image
    if bad == 'other':
        spec = minigame_spec(20237)
    if bad == 'jp':
        monkeypatch.setattr(opening, 'game_lang', lambda: 'jp')
    if bad == 'shape':
        ui.device.image = frame[:360, :640]
    if bad == 'missing':
        spec = replace(spec, objects=spec.objects[1:])
    if bad == 'changed':
        spec = replace(spec, objects=(replace(spec.objects[0], dx=12.), *spec.objects[1:]))
    assert opening.fire_hud(ui, spec) is (bad is None)


@pytest.mark.parametrize('frames,expected', [
    ([BEFORE, FADE, ACTIVE, ACTIVE], DONE),
    ([BEFORE, FADE, ACTIVE, BEFORE], FAILED),
    ([FADE, ACTIVE, BEFORE, ACTIVE], FAILED),
    ([BEFORE] * 4, FAILED),
])
def test_second_toggle_requires_two_consecutive_active_frames(monkeypatch, frames, expected):
    spec = minigame_spec(10270)
    ui = _altar(spec, monkeypatch)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.state = BEFORE
    _scores(ui, lambda: ui.state)

    def loop(**kwargs):
        for i in range(4):
            if len(ui.clicked) == 1:
                ui.state = frames[i] if kwargs.get('timeout') == 5. else ACTIVE
            else:
                ui.state = BEFORE
            yield None

    ui.loop = loop
    assert ui.solve_t09_spirit_steps(spec) == expected
    assert ui.clicked == ['调查'] * (2 if expected == DONE else 1)
    assert ui.chest_count == int(expected == DONE)


def test_partly_played_altar_never_repeats_the_initial_toggle(monkeypatch):
    ui = _altar(minigame_spec(10270), monkeypatch)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.nav_walk = load_walk
    ui.is_field_combat = lambda: False
    ui.nav_flight_clear_of_gates = lambda *a: True
    _scores(ui, lambda: ACTIVE)
    assert ui.solve_t09_spirit_steps(minigame_spec(10270)) == FAILED
    assert not ui.clicked and not ui.chest_count
