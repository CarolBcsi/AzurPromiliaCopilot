"""PL12039's landing in the tree and the measured dialogue spot half a metre away."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camps, dulu, escort, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'overlay', 'one_before', 'moving', 'turning', 'far', 'wrong_plane', 'global', 'gate',
    'battle', 'mounted', 'flying', 'protected', 'plate', 'prompt_before', 'no_ground',
    'one_after', 'frozen_position', 'wrong_row', 'ambiguous', 'off_centre', 'shifted', 'dialog',
    'late_plate', 'late_special', 'late_bars', None,
])
def test_herd_dialogue_corrects_one_verified_landing_before_rereading(monkeypatch, bad):
    spec = minigame_spec(20002 if bad == 'other' else 12039)
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui._mg_trigger_prompt.return_value = 'overlay' if bad == 'overlay' else None
    ui._has_nav_context.return_value = ui.is_in_main.return_value = True
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = None
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.is_combo.return_value = bad == 'battle'
    ui.is_mounted.return_value = bad == 'mounted'
    ui.is_flying.return_value = bad == 'flying'
    ui._mg_is_challenge_hud.return_value = ui.is_auto_fighting.return_value = ui.is_field_combat.return_value = False
    pulse, start = Mock(), Mock(return_value=False)
    monkeypatch.setattr(dulu, 'walk_pulse', pulse)
    monkeypatch.setattr(dulu, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(escort, '_start_herd', start)
    if bad == 'no_ground':
        monkeypatch.setattr('tasks.explore.minigames.cage_route._floor', lambda *a: None)
    frame = 0

    def frames(skip_first, **kw):
        nonlocal frame
        assert not skip_first
        for _ in range(1 if bad == ('one_after' if pulse.called else 'one_before') else 2):
            frame += 1
            yield None

    def update(*a, **k):
        pos = (423.07, 212.09) if frame < 3 or bad == 'frozen_position' else (423.14, 211.58)
        if bad == 'moving' and frame == 2:
            pos = (423.34, 212.09)
        elif bad == 'far':
            pos = (424.5, 212.09)
        return SimpleNamespace(position=pos, local=bad != 'global', similarity=.95, inlier=.8,
                               plane=101000 if bad == 'wrong_plane' else spec.plane,
                               camera=44 if bad == 'turning' and frame == 2 else 17.5)

    def rows(_):
        if (frame <= 2 and bad != 'prompt_before') or bad == 'frozen_position':
            return [SimpleNamespace(ocr_text='文', center=(975, 458)),
                    SimpleNamespace(ocr_text='554m', center=(976, 493))]
        centre = (809, 364)
        if bad == 'off_centre':
            centre = (850, 330)
        elif bad == 'shifted' and frame == 4:
            centre = (817, 364)
        return [SimpleNamespace(ocr_text='对话记录' if bad == 'wrong_row' else '对话',
                                center=centre, button='talk')] * (2 if bad == 'ambiguous' else 1)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = update
    ui.appear.side_effect = lambda _: bad == 'dialog' and frame == 4
    ui.field_special_kibo.side_effect = lambda: (
        'rare' if bad == 'protected' or (bad == 'late_special' and frame == 4) else None)
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'plate' else []
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'late_plate' and frame == 4)
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda _: [1] if bad == 'late_bars' and frame == 4 else [])
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert escort.dulu_herding(ui, spec) == FAILED
    ui._mg_move_to.assert_called_once()
    ui._mg_trigger_prompt.assert_called_once()
    if bad in ('one_after', 'frozen_position', 'wrong_row', 'ambiguous', 'off_centre', 'shifted', 'dialog',
               'late_plate', 'late_special', 'late_bars', None):
        pulse.assert_called_once_with(ui.device, pytest.approx(158., abs=2.), 319)
    else:
        pulse.assert_not_called()
    if bad is None:
        ui.device.click.assert_called_once_with('talk')
        start.assert_called_once_with(ui, spec, 3)
    else:
        ui.device.click.assert_not_called()
        start.assert_not_called()
    ui._mg_sprint_batch.assert_not_called()
    ui.field_fight.assert_not_called()
