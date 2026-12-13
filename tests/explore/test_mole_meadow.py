"""Replay checks for the two T24 boards at the road and meadow."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from module.base.button import get_button
from tasks.explore.minigames import mole
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_mole import _playback


@pytest.mark.parametrize('text, expected', [
    ('001110', (0, 10, 10)), ('001115', (0, 15, 15)), ('09 11 10', (9, 1, 10)),
    ('001108', (0, 8, 8)), ('07 11 08', (7, 1, 8)), ('081108', (8, 0, 8)),
    ('091108', (0, 0, 0)), ('001109', (0, 0, 0)), ('x001108', (0, 0, 0)),
    ('101115', (10, 5, 15)), ('151115', (15, 0, 15)), ('0/8', (0, 8, 8)),
    ('0110', (0, 0, 0)), ('00110', (0, 10, 10)), ('001116', (0, 0, 0)),
    ('06110', (6, 4, 10)), ('11110', (0, 0, 0)), ('00115', (0, 0, 0)),
    ('001210', (0, 0, 0)), ('111110', (0, 0, 0)), ('x001115', (0, 0, 0)),
])
def test_t24_panel_edges_require_two_full_numbers_and_known_separator(monkeypatch, text, expected):
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    assert mole.OCR_MOLE_GOAL.format_result(text) == expected


def _holes(spec):
    return [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]


def _meadow(*, question=True, gold=True, offset=0, mound=True):
    image = np.full((720, 1280, 3), 85, np.uint8)
    if mound:
        image[380:428, 738:805] = get_button(mole.MG_MOLE_MEADOW_MOUND).templates[0].image
    if question:
        symbol = get_button(mole.MG_MOLE_QUESTION).templates[1].image
        tile = cv2.resize(symbol, None, fx=1.2, fy=1.2)
        if not gold:
            tile = cv2.cvtColor(cv2.cvtColor(tile, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
        h, w = tile.shape[:2]
        x, y = 817 + offset - w // 2, 366 - h // 2
        image[y:y+h, x:x+w] = tile
    return image


@pytest.mark.parametrize('case', [
    'raised', 'no_symbol', 'no_mound', 'wrong_colour', 'wrong_offset', 'wrong_yaw', 'far', 'other_board', 'jp',
])
def test_12056_close_mound_requires_a_gold_question_and_matching_hole(monkeypatch, case):
    monkeypatch.setattr(mole, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    spec = minigame_spec(12056)
    fix = SimpleNamespace(position=(315.87, 242.13), camera=321., local=True)
    if case == 'wrong_yaw':
        fix.camera = 170.
    if case == 'far':
        fix.position = (315.87, 237.)
    image = _meadow(question=case != 'no_symbol', gold=case != 'wrong_colour',
                    offset=22 if case == 'wrong_offset' else 0, mound=case != 'no_mound')
    holes = _holes(spec)
    board = minigame_spec(12055) if case == 'other_board' else spec
    visible = mole._visible_hole(image, fix, holes, board)
    if case == 'raised':
        assert visible == (pytest.approx(2.47, abs=.01), holes[2])
    else:
        assert visible is None


def test_12055_shadow_guides_staging_without_identifying_an_exposed_target(monkeypatch):
    spec = minigame_spec(12055)
    holes = _holes(spec)
    fix = SimpleNamespace(position=(-214.93, -575.63), camera=0., local=True)
    image = np.full((720, 1280, 3), 85, np.uint8)
    image[353:395, 622:711] = get_button(mole.MG_MOLE_SHADED_RING).templates[0].image
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    assert mole._front_ring(image, fix, holes, spec) == holes[3]
    assert mole._visible_hole(image, fix, holes, spec) is None
    assert mole._front_ring(image, fix, holes, minigame_spec(12056)) is None
    monkeypatch.setattr(mole, 'game_lang', lambda: 'jp')
    assert mole._front_ring(image, fix, holes, spec) is None
    assert mole.OCR_MOLE_GOAL.format_result('001115') == (0, 0, 0)


def test_12055_recheck_enlarged_rim_after_forward_step(monkeypatch):
    spec = minigame_spec(12055)
    holes = _holes(spec)
    start = (-214.93, -575.63)
    fix = SimpleNamespace(position=(-214.73, -573.74), camera=0., local=True)
    image = np.full((720, 1280, 3), 85, np.uint8)
    template = get_button(mole.MG_MOLE_SHADED_RING).templates[0].image
    # A 1.90m step brings the rim from 6.29m to 4.38m on the same bearing.
    tile = cv2.resize(template, None, fx=1.228, fy=1.228)
    h, w = tile.shape[:2]
    x, y = 692 - w // 2, 401 - h // 2
    image[y:y+h, x:x+w] = tile
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    assert mole._follow_ring(image, fix, holes, start, holes[3], spec)
    assert not mole._follow_ring(image, fix, holes, fix.position, holes[3], spec)
    monkeypatch.setattr(mole, 'game_lang', lambda: 'jp')
    assert not mole._follow_ring(image, fix, holes, start, holes[3], spec)


@pytest.mark.parametrize('gap, expected_walks', [(.75, 1), (3.52, 0)])
def test_12056_two_recent_unaligned_views_can_only_approach(monkeypatch, gap, expected_walks):
    identify = mole._visible_hole
    ui, _, _, fix = _playback(monkeypatch, [])
    spec = minigame_spec(12056)
    fix.position, fix.camera, fix.rotation = (315.87, 242.13), 321., 128.
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(mole, '_visible_hole', identify)
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: mole.OCR_MOLE_GOAL.format_result('001115'))
    ui.now = 0.
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: ui.now))

    def frames(**kwargs):
        ui.score = 0
        ui.device.image = _meadow()
        yield None
        ui.now += gap
        yield None

    ui.loop = frames
    mole._play(ui, spec, _holes(spec))
    assert mole.walk_pulse.call_count == expected_walks
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
