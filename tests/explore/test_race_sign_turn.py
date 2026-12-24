"""PL10077: leave the successful .47m and .92m approaches unchanged."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race
from tasks.explore.minigames import race_sign_turn as sign
from tasks.explore.minigames import race_water_sign
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk


def _session(monkeypatch, case):
    spec = minigame_spec(10077)
    course = race.Course.from_spec(spec)
    ui = Mock()
    ui.i = 0
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui._has_nav_context.return_value = ui.is_in_main.return_value = True
    ui.is_field_locked_on.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.appear.side_effect = lambda button, **kw: case == 'popup' and ui.i == 1
    ui.match_white.return_value = ui._mg_is_challenge_hud.return_value = False
    ui.is_field_combat.side_effect = lambda: case == 'combat' and ui.i == 3
    ui.hp_ratio.side_effect = lambda: .84 if case == 'hit' and ui.i == 1 else 1.
    ui.field_special_kibo.side_effect = lambda: 'special' if case == 'special' and ui.i == 4 else None
    ui.field_kibo_plates.side_effect = lambda: [object()] if case == 'wild' and ui.i == 2 else []
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = case == 'gate'
    ui.nav_flight_clear_of_gates.return_value = case != 'wall'
    ui.nav_height_here.return_value = 205. if case == 'floor' else 213.7
    ui._mg_move_to.return_value = True
    ui._mg_trigger_prompt.return_value = None

    def frames(**kw):
        for i in range(1 if case == 'single' and ui.i >= 2 else 2):
            ui.i += 1
            ui.device.image[120:240, 240:420] = 0 if case == 'frozen' else ui.i * 35
            yield i

    def locate(frame, rotation):
        assert rotation
        point = {'b': (186.93, -244.), 'c': (186.91, -243.43), 'away': (188., -244.25)}.get(case, sign.LANDING)
        if case == 'drift' and ui.i == 3:
            point = (186.62, -243.95)
        facing = 327. if ui.i < 3 or case == 'still_away' else 117.
        return SimpleNamespace(position=point, local=case != 'global', plane=101000 if case == 'plane' else 100000,
                               camera=25. if case == 'camera' else 322.1, rotation=facing,
                               similarity=.951, inlier=.3 if case == 'weak_position' else .769)

    def rows(_):
        row = SimpleNamespace(ocr_text='坐骑挑战', score=1., center=(825, 364), button='exact')
        if ui.i < 3:
            if case == 'unknown' and ui.i == 2:
                row.ocr_text = '调查'
                return [row]
            return []
        if case == 'missing':
            return []
        if case == 'substring':
            row.ocr_text = '开启坐骑挑战'
        if case == 'generic':
            row.ocr_text = '挑战开始'
        if case == 'score':
            row.score = .7
        if case == 'offset':
            row.center = (818, 332)
        if case == 'moving':
            row.center = (818 if ui.i == 3 else 831, 364)
        return [row] * (2 if case == 'multiple' else 1)

    monkeypatch.setattr(sign, 'walk_pulse', Mock())
    monkeypatch.setattr(race, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(sign, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_water_sign, 'enemy_bars', lambda _: [1] if case == 'bar' and ui.i == 2 else [])
    monkeypatch.setattr(race_water_sign, '_close_plate', lambda _: case == 'close' and ui.i == 2)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    if case == 'competing':
        monkeypatch.setattr(sign, 'load_objects', lambda _: SimpleNamespace(objects={
            'challenge': [[187.3, -244.2, 213.6, 300338, 6040000]], 'npc': [[186., -244., 213.6, 100, 1]]}))
    ui.minimap.update.side_effect = locate
    ui.loop.side_effect = frames
    return ui, spec, course


@pytest.mark.parametrize('bad', [
    None, 'global', 'weak_position', 'plane', 'popup', 'combat', 'hit', 'wild', 'special', 'close', 'bar',
    'camera', 'still_away', 'drift', 'wall', 'gate', 'competing', 'floor', 'frozen', 'single', 'unknown',
    'generic', 'substring', 'score', 'multiple', 'moving', 'offset', 'missing',
])
def test_10077_empty_landing_needs_an_exact_fresh_pair_after_turning(monkeypatch, bad):
    ui, spec, course = _session(monkeypatch, bad)
    assert sign.retry_flight_sign(ui, spec, course) is (bad is None)
    if bad is None:
        ui.device.click.assert_called_once_with('exact')
        sign.walk_pulse.assert_called_once_with(ui.device, pytest.approx(-200.2, abs=.2), 110)
    else:
        ui.device.click.assert_not_called()
    if bad in ('global', 'weak_position', 'plane', 'popup', 'hit', 'wild', 'close', 'bar', 'camera', 'wall',
               'gate', 'competing', 'floor', 'frozen', 'unknown'):
        sign.walk_pulse.assert_not_called()
    assert sign.walk_pulse.call_count <= 1
    ui._mg_move_to.assert_not_called()
    ui._mg_trigger_prompt.assert_not_called()
    ui.camera_set.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('case', ['b', 'c', 'away', 'unknown', 'multiple'])
def test_10077_only_uses_the_specific_close_landing_in_the_start_flow(monkeypatch, case):
    ui, spec, course = _session(monkeypatch, case)
    monkeypatch.setattr(race, '_drawer', lambda *args: False)
    assert not race._start(ui, spec, course)
    original = case in ('b', 'c', 'away')
    # The ordinary recheck, then a step to three sides of the sign (_sign_retry)
    assert ui._mg_move_to.call_count == (5 if original else 1)
    assert ui._mg_trigger_prompt.call_count == (5 if original else 1)
    assert sign.walk_pulse.call_count == int(case == 'multiple')
    ui.device.click.assert_not_called()


def test_10077_exact_turn_still_requires_the_existing_drawer_and_two_score_reads(monkeypatch):
    ui, spec, course = _session(monkeypatch, None)
    original = ui.loop.side_effect

    def frames(**kw):
        if not ui.device.click.called:
            yield from original(**kw)
            return
        yield from range(3)

    ui.loop.side_effect = frames
    ui.is_in_main.side_effect = lambda: ui.device.click.call_count != 1
    ui._mg_is_challenge_hud.side_effect = lambda: ui.device.click.call_count == 2
    ui.handle_guide_card.return_value = False
    ui.match_multi.return_value, ui._mg_stars_before = [], None
    monkeypatch.setattr(race, '_drawer', lambda *args: ui.device.click.call_count == 1)
    score = Mock(return_value=0)
    monkeypatch.setattr(race, '_score', score)
    assert race._start(ui, spec, course)
    assert [call.args[0] for call in ui.device.click.call_args_list] == ['exact', race.MG_DRAWER_START]
    assert score.call_count == 2
    assert sign.walk_pulse.call_count == 1
    assert ui._mg_move_to.call_count == ui._mg_trigger_prompt.call_count == 1
    ui._mg_face_nearby.assert_not_called()
