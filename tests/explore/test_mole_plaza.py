"""PL12055: wait at the sign through the lock signal and discard all earlier targets."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import mole, mole_sand
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import SKIP


def _session(monkeypatch, bad=None):
    ui = Mock()
    spec = minigame_spec(12055)
    ui._mole_sign_read = spec.id if bad != 'owner' else None
    ui.appear.side_effect = lambda button: button == mole.POPUP_CONFIRM and bad == 'popup' and ui.i == 1
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = ui.is_flying.return_value = False
    ui.is_field_combat.return_value = False
    ui.is_mounted.side_effect = lambda: bad == 'mounted' and ui.i == 2
    ui.is_field_locked_on.side_effect = lambda: ui.i < 2 or bad == 'locked' or (bad == 'again' and ui.i == 3)
    here = (-215.57, -575.68)
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=(-215., -575.) if bad == 'drift' and ui.i == 2 else here, plane=spec.plane,
        local=bad != 'global', camera=4., similarity=.95, inlier=.73)
    monkeypatch.setattr(mole, '_round_hud', lambda *_: bad != 'no_hud')
    monkeypatch.setattr(mole, '_protected', lambda _: bad == 'plate' and ui.i == 1)
    monkeypatch.setattr(mole, '_locked', lambda _: ui.is_field_locked_on())
    monkeypatch.setattr(mole, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(mole, 'enemy_bars', lambda _: [1] if bad == 'enemy' and ui.i == 2 else [])
    monkeypatch.setattr(mole_sand, '_white_icons', lambda _: bad != 'no_icons')
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (0, 0, 0) if bad == 'ocr' else (0, 10, 10))
    monkeypatch.setattr(mole, 'walk_pulse', Mock(side_effect=AssertionError))

    def frames(**kw):
        for ui.i in range(3 if bad == 'single' else 4):
            ui.device.image = np.full((720, 1280, 3), ui.i * (3 if bad == 'frozen' else 50), np.uint8)
            yield

    ui.loop.side_effect = frames
    ui.i = 0
    return ui, spec, here


@pytest.mark.parametrize('bad', [
    None, 'owner', 'locked', 'no_icons', 'single', 'again', 'drift', 'global', 'frozen', 'enemy',
    'plate', 'no_hud', 'ocr', 'mounted', 'popup', 'jp',
])
def test_12055_plaza_wait_never_acts_on_a_lock_or_a_single_clear_frame(monkeypatch, bad):
    ui, spec, here = _session(monkeypatch, bad)
    assert mole._wait_plaza_clear(ui, spec, here) is (bad is None)
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()


def test_12055_after_wait_still_requires_a_fresh_safe_view(monkeypatch):
    ui, spec, _ = _session(monkeypatch)
    ui.is_field_locked_on.side_effect = lambda: True
    wait = Mock(return_value=True)
    monkeypatch.setattr(mole, '_wait_plaza_clear', wait)
    monkeypatch.setattr(mole, '_visible_hole', Mock(side_effect=AssertionError))
    assert mole._play(ui, spec, []) == SKIP
    wait.assert_called_once()
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
