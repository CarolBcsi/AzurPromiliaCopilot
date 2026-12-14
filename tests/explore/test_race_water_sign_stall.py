"""A stalled walk at 17:56 left PL20041's actual ride row visible, without reaching the waypoint."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.explore.minigames import race, race_water_sign as sign
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tests.explore.test_race_water_sign import _session


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'noise', 'single', 'timed_out', 'slow', 'swapped', 'stale', 'multiple', 'offset', 'other',
    'weak_text', 'empty', 'wrong_side', 'drift', 'missing_arrow', 'backwards', 'flight', 'wild', 'rare', 'enemy',
    'popup', 'reward', 'locked', 'hp', 'held', 'plane', 'global', 'weak', 'jp', 'changed', 'region',
])
def test_stalled_water_sign_requires_two_new_safe_readings(monkeypatch, clock, bad):
    ui, _, _ = _session(monkeypatch)
    spec = minigame_spec(20041)
    course = race.Course.from_spec(spec)
    if bad == 'changed':
        course = replace(course, gold=55)
    if bad == 'region':
        spec = minigame_spec(20117)
    if bad == 'jp':
        monkeypatch.setattr(sign, 'game_lang', lambda: 'jp')
    ui.joystick.is_down = bad == 'held'
    ui.is_hp_bar.return_value = True
    ui.is_flying.return_value = bad == 'flight'
    ui.is_field_locked_on.return_value = bad == 'locked'
    ui.hp_ratio.side_effect = lambda: .90 if bad == 'hp' and ui.image_id == 2 else 1.
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'rare' and ui.image_id == 2 else None
    ui.field_kibo_plates.side_effect = lambda: [object()] if bad == 'wild' and ui.image_id == 2 else []
    ui.appear.side_effect = lambda b: ui.image_id == 2 and b == {
        'popup': sign.POPUP_CONFIRM, 'reward': sign.GET_REWARD}.get(bad)
    ui.click_interval.return_value = True
    monkeypatch.setattr(sign, 'enemy_bars', lambda _: [object()] if bad == 'enemy' and ui.image_id == 2 else [])

    def frames(**kw):
        assert not kw['skip_first']
        for ui.image_id in range(1, 2 if bad == 'single' else 3):
            clock.tick(5.1 if bad == 'timed_out' else 2.2 if bad == 'stale' else .6)
            ui.device.image[120:240, 260:460] = 60 * ui.image_id
            if ui.image_id == 2 and bad in ('duplicate', 'noise'):
                ui.device.image[120:240, 260:460] = 65 if bad == 'noise' else 60
            yield

    def locate(image, rotation):
        assert rotation
        p = (45.03, 1250.72)
        if bad == 'wrong_side':
            p = (43.35, 1249.89)
        if bad == 'drift' and ui.image_id == 2:
            p = (44.85, 1250.72)
        return SimpleNamespace(position=p, local=bad != 'global', plane=100000 if bad == 'plane' else spec.plane,
                               rotation={'missing_arrow': None, 'backwards': 19.}.get(bad, 201.),
                               similarity=.979, inlier=.5 if bad == 'weak' else .589)

    def rows(image):
        if bad == 'empty':
            return []
        if bad == 'slow':
            clock.tick(1.1)
        if bad == 'swapped':
            ui.device.image = image.copy()
        row = SimpleNamespace(ocr_text='开启坐骑挑战' if bad == 'other' else '坐骑挑战',
                              center=(825, 391) if bad == 'offset' else (825, 364),
                              score=.7 if bad == 'weak_text' else 1., button=f'row{ui.image_id}')
        return [row] * (2 if bad == 'multiple' else 1)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert sign.stalled_water_sign(ui, spec, course) is (bad is None)
    if bad:
        ui.click_interval.assert_not_called()
    else:
        ui.click_interval.assert_called_once_with('row2', interval=2.)
    ui._mg_move_to.assert_not_called()
    ui.camera_set.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('opened', [True, False])
def test_20041_after_stall_only_the_regular_drawer_can_start_the_race(monkeypatch, opened):
    ui, _, _ = _session(monkeypatch)
    spec = minigame_spec(20041)
    course = race.Course.from_spec(spec)
    ui._mg_move_to.side_effect = [True, False]
    ui._mg_trigger_prompt.return_value = None
    ui.loop.side_effect = lambda **kwargs: range(2)
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    monkeypatch.setattr(race, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(sign, 'stalled_water_sign', lambda *args: opened)
    assert not race._start(ui, spec, course)
    assert ui._mg_move_to.call_count == 2
    assert ui._mg_settle.call_count == int(opened)
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
