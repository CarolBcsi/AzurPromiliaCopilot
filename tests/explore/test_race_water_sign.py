"""Reproduce the empty west approach, later knockback and the verified 6040310 row."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_water_sign as sign
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk


def _session(monkeypatch, bad=None):
    spec = minigame_spec(20117)
    course = race.Course.from_spec(spec)
    ui = Mock()
    ui.image_id = 0
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_field_locked_on.return_value = False
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.image_id == 4
    ui._mg_is_challenge_hud.return_value = ui.match_white.return_value = False
    ui.appear.side_effect = lambda *a, **k: bad == 'popup' and ui.image_id == 4
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'rare' and ui.image_id == 4 else None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'plate' and ui.image_id == 1 else []
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.nav_gate_at.return_value = False
    ui.nav_height_here.return_value = 240. if bad == 'layer' else 234.73
    ui.nav_walk.side_effect = load_walk
    ui.hp_ratio.side_effect = lambda: .892 if bad == 'hit' and ui.image_id == 3 else 1.
    ui._mg_move_to.return_value = bad != 'move'

    def frames(**kw):
        assert not kw['skip_first']
        for i in range(1 if bad == 'one' and ui._mg_move_to.called else 2):
            ui.image_id += 1
            if not (bad == 'frozen' and ui.image_id == 4):
                ui.device.image[120:200, 320:400] = 45 * ui.image_id
            yield None

    def update(*a, **k):
        pos = sign.NORTH[:2] if ui._mg_move_to.called else sign.WEST
        if bad == 'displaced':
            pos = (-71.19, 571.72)
        if bad == 'drift' and ui.image_id == 4:
            pos = (pos[0] + .45, pos[1])
        return SimpleNamespace(position=pos, local=bad != 'global', plane=spec.plane, similarity=.98, inlier=.62)

    def rows(_):
        if bad == 'empty' or (bad not in ('west', 'unknown_west') and not ui._mg_move_to.called):
            return []
        text = {'dialogue': '对话', 'unknown_west': '采集', 'substring': '开启坐骑挑战', 'other': '挑战开始'}.get(
            bad, '坐骑挑战')
        row = SimpleNamespace(ocr_text=text, score=.61 if bad == 'weak' else 1.,
                              center=(825, 391) if bad == 'offset' else (825, 364), button='exact')
        return [row] * (2 if bad == 'multiple' else 1)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = update
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(sign, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(sign, 'enemy_bars', lambda _: [1] if bad == 'bars' and ui.image_id == 4 else [])
    monkeypatch.setattr(sign, '_close_plate', lambda _: bad == 'close' and ui.image_id == 1)
    return ui, spec, course


def test_20117_same_level_water_only_away_from_the_encounter(monkeypatch):
    ui, spec, course = _session(monkeypatch)
    walk = load_walk(spec.plane)
    assert sign._north_path(ui, walk, (-71.93, 573.20), course.entrance)
    assert not sign._north_path(ui, walk, (-71.19, 571.72), course.entrance)
    assert not sign._north_path(ui, walk, (-71.28, 573.26), course.entrance)
    assert 3.5 < math.dist(sign.NORTH[:2], course.entrance[:2]) < 4.
    assert math.dist(sign.NORTH[:2], sign.ENCOUNTER) > 8.
    assert not sign._surface(walk.mesh, sign.ENCOUNTER)


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'wall', 'global', 'displaced', 'layer', 'hit', 'combat', 'bars', 'rare', 'plate', 'close',
    'move', 'popup', 'empty', 'dialogue', 'substring', 'other', 'unknown_west', 'multiple', 'weak', 'offset',
    'drift', 'jp', 'other_sign', 'west', None,
])
def test_20117_only_an_exact_fresh_pair_can_open_the_drawer(monkeypatch, bad):
    ui, spec, course = _session(monkeypatch, bad)
    if bad == 'other_sign':
        spec = minigame_spec(20039)
    assert sign.retry_water_sign(ui, spec, course) == (bad in (None, 'west'))
    if bad in (None, 'west'):
        ui.device.click.assert_called_once_with('exact')
        assert ui.image_id == (2 if bad == 'west' else 4)
    else:
        ui.device.click.assert_not_called()
    if bad in ('wall', 'global', 'displaced', 'layer', 'plate', 'close', 'unknown_west', 'jp', 'other_sign', 'west'):
        ui._mg_move_to.assert_not_called()
    else:
        ui._mg_move_to.assert_called_once_with(spec.plane, sign.NORTH, threshold=.55, speed='walk',
                                              allow_fly=False, timeout=8.)
    ui._mg_trigger_prompt.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
