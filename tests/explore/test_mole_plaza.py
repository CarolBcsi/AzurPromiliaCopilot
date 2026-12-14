"""PL12055: wait at the sign through the lock signal and discard all earlier targets."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.base.button import get_button
from tasks.explore.minigames import mole, mole_plaza, mole_sand, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_minigame_mole import _playback


def _view(monkeypatch, n=3):
    ui, spec, _, fix = _playback(monkeypatch, [0] * n)
    fix.position, fix.camera = (-214.98, -575.63), 347.
    fix.local, fix.plane = True, spec.plane
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    monkeypatch.setattr(mole, '_visible_hole', lambda *args: None)
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(mole_plaza, 'game_lang', lambda: 'cn')
    return ui, spec, fix, holes


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'missing', 'plane', 'global', 'weak', 'angle', 'away', 'wrong_hole', 'occluded',
])
@pytest.mark.parametrize('camera', [347., 351.5])
def test_000820_skip_only_the_correction_from_the_two_ring_view(monkeypatch, bad, camera):
    ui, spec, fix, holes = _view(monkeypatch)
    if camera == 351.5:
        fix.position, fix.camera = (-214.91, -575.72), camera
    if bad == 'jp':
        monkeypatch.setattr(mole, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(12056)
    if bad == 'missing':
        holes.pop()
    if bad == 'plane':
        fix.plane = 101000
    if bad == 'global':
        fix.local = False
    if bad == 'weak':
        fix.inlier = .55 if camera == 351.5 else .45
    if bad == 'angle':
        fix.camera = 359.
    if bad == 'away':
        fix.position = (-214.20, -575.65)
    if bad == 'occluded':
        monkeypatch.setattr(mole, '_project_x', lambda *a: 640.)
    point = mole._view_hole(fix, holes)
    error = angle_diff(bearing(fix.position, point), fix.camera)
    if bad == 'wrong_hole':
        error += 1.
    assert mole._plaza_framed(spec, fix, holes, error) is (bad is None)
    ui.joystick.camera_turn.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'single', 'different', 'plate', 'dialog'])
def test_000820_reading_the_sign_still_needs_two_matching_rows(monkeypatch, bad):
    ui, spec, _, _ = _view(monkeypatch, 4)
    ui.appear = lambda a: a == mole.POPUP_CONFIRM and bad == 'dialog'
    row = ('阅读', 'sign')
    rows = iter([row, None if bad == 'single' else ('调查', 'other') if bad == 'different' else row])
    read = Mock(side_effect=lambda *a, **k: next(rows, None))
    monkeypatch.setattr(runner, 'find_safe_interact_row', read)
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    assert mole.observe_mole(ui, spec) in (FAILED, SKIP)
    if bad:
        ui.device.click.assert_not_called()
    else:
        ui.device.click.assert_called_once_with('sign')
        assert read.call_count == 2
    ui.joystick.camera_turn.assert_not_called()
    ui.field_attack.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('case', ['empty', 'single', 'locked', 'plate', 'enemy', 'mounted', 'score', 'ring'])
def test_000831_camera_veto_never_replaces_the_normal_field_guards(monkeypatch, clock, case):
    ui, spec, _, holes = _view(monkeypatch, 1 if case == 'single' else 3)
    ui._mole_sign_read = spec.id
    ui.nav_walk = load_walk
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=clock.perf_counter))
    frames = ui.loop

    def timeline(**kw):
        for frame in frames(**kw):
            clock.tick(.5)
            yield frame

    ui.loop = timeline
    if case != 'empty':
        ui.device.image[363:389, 799:879] = get_button(mole.MG_MOLE_RING).templates[0].image
    if case == 'locked':
        ui.is_field_locked_on = lambda: True
        monkeypatch.setattr(mole, '_wait_plaza_clear', lambda *a: False)
    if case == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    if case == 'enemy':
        monkeypatch.setattr(mole, 'enemy_bars', lambda _: [object()])
    if case == 'mounted':
        ui.is_mounted = lambda: True
    if case == 'score':
        monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (0, 0, 0))
    result = mole._play(ui, spec, holes)
    assert result == (SKIP if case in ('locked', 'plate', 'enemy', 'mounted') else FAILED)
    assert mole.walk_pulse.call_count == int(case == 'ring')
    ui.joystick.camera_turn.assert_not_called()
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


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
