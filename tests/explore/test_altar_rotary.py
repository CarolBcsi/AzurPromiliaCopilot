"""PL10210: a verified investigation is needed before looking for the three rotating layers."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import altar, altar_rotary as rotary
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_altar import _row, _ui


def _image():
    a = np.zeros((720, 1280, 3), np.uint8)
    a[84:276, 780:782] = 241
    a[80:277, 869:871] = 250
    a[150:311, 800:807] = (87, 118, 241)
    a[154:161, 804:822] = (87, 118, 241)
    return a


@pytest.mark.parametrize('bad', [
    None, 'left', 'no_glyph', 'short', 'solid', 'multiple', 'shape', 'grey', 'extra',
])
def test_outline_and_glyph_are_both_required(bad):
    a = _image()
    if bad == 'left':
        a[:, :790] = 0
    if bad == 'short':
        a[:174] = 0
    if bad == 'solid':
        a[80:276, 780:803] = 245
    if bad == 'multiple':
        a[150:311, 831:838] = (87, 118, 241)
        a[154:161, 831:851] = (87, 118, 241)
    if bad == 'shape':
        a = a[:480]
    if bad == 'grey':
        a[:, 799:823] = 163
    if bad == 'no_glyph':
        a[:, 799:823] = 0
    if bad == 'extra':
        a[87:290, 612:614] = 240
    assert rotary._outlined_pillar(a) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'before', 'missing', 'wrong_layer', 'uncertain', 'gateway', 'global',
    'weak', 'extra', 'wrong', 'one', 'frozen', 'target', 'popup', 'moved', 'unknown',
    'one_layer', 'no_response', 'already_rings', 'guard',
])
def test_investigate_once_only_after_the_original_three_objectives(monkeypatch, bad):
    spec = minigame_spec(10201)
    child = altar.child_playable_spec(spec, 10210)
    goals = altar.repair_goals(spec)
    ui = _ui(spec)
    ui.nav_walk = load_walk
    ui.nav_height_here = lambda p: None if bad == 'uncertain' else 187.56 if bad == 'wrong_layer' else 108.06
    ui.nav_gate_at = lambda *a: bad == 'gateway'
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui._mg_diag = Mock()
    ui.appear = lambda a, **kw: a == altar.MG_SUBMAP_CHALLENGE_CHECK or (
        bad == 'popup' and a == altar.POPUP_CONFIRM)
    ui.is_in_main = lambda: not (bad == 'unknown' and ui.clicks)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(637.3 if bad == 'moved' and ui.tick else 636.98, -155.43),
        local=bad != 'global', plane=100000, camera=266.9, similarity=.94, inlier=.8)
    monkeypatch.setattr(rotary, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(altar, '_quiet_entrance', lambda _: bad != 'guard')
    labels = [_row(title + '0/1', (126, 260 + 26 * i)) for i, title in enumerate(goals)]
    monkeypatch.setattr(altar.OCR_ALTAR_ROWS_CN, 'detect_and_ocr', lambda _: labels[:2] if bad == 'missing' else labels)

    def frames(**kw):
        for ui.tick in range(1 if bad == 'one' else 5):
            ui.device.image = _image()
            ui.device.image[125:220, 290:402] = 40 * ui.tick if bad != 'frozen' else 0
            yield

    def prompt(_):
        if bad == 'already_rings' or ui.clicks and bad != 'no_response':
            return [_row(label) for label in (altar.RINGS[:1] if bad == 'one_layer' else altar.RINGS)]
        row = _row('开启宝箱' if bad == 'wrong' else '调查', (809, 364))
        row.score = .65 if bad == 'weak' else .99
        return [row, _row('H', (843, 293))] + ([_row('对话', (810, 410))] if bad == 'extra' else [])

    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', prompt)
    ui.loop = frames
    if bad == 'other':
        child = altar.child_playable_spec(minigame_spec(10194), 10217)
    pillar = child.object_world_pos(child.objects_by_spawner(6021530)[int(bad != 'target')])
    expected = None if bad in ('jp', 'other') else bad in (None, 'already_rings')
    assert rotary.investigate(ui, child, pillar, int(bad == 'before'), goals) is expected
    assert ui.clicks == (['调查'] if bad in (None, 'one_layer', 'unknown', 'no_response') else [])
    if bad == 'unknown':
        assert ui._mg_exit_unresolved
    ui._mg_claim_all_rewards.assert_not_called()
