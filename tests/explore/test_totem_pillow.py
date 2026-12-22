"""The PL20100 preview is separate from build, start, teardown and payment confirmations."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.ocr.ocr import BoxedResult
from tasks.explore.minigames import runner, totem_pillow as pillow
from tasks.explore.minigames.data import minigame_spec


@pytest.fixture
def pillow_ui(monkeypatch):
    spec = minigame_spec(20100)
    ui = Mock()
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    for fn in (ui._mg_is_challenge_hud, ui.appear, ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_combo,
               ui.is_auto_fighting, ui.is_field_locked_on, ui.nav_gate_at):
        fn.return_value = False
    ui.joystick.is_down = False
    ui.hp_ratio.return_value = 1.
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.fix = SimpleNamespace(plane=spec.plane, position=(-98.51, 622.22), camera=133.9, rotation=145.,
                             similarity=.98, inlier=.55, local=True)
    ui.minimap.update.return_value = ui.fix
    ui.row = BoxedResult((789, 351, 862, 377), '堆叠抱枕', .997)
    ui.now = 0.
    ui.second = lambda: None
    ui.frames = 2
    ui.delta = 64

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(ui.frames):
            ui.index = i
            ui.now += .5
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 260:360] = ui.index * ui.delta
            if ui.index == 1:
                ui.second()
            ui.device.click.assert_not_called()
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(pillow, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', Mock(return_value=[ui.row]))
    return ui, spec


@pytest.mark.parametrize('bad', [
    None, 'title', 'gold', 'silver', 'start', 'other_board', 'jp', 'popup', 'paused', 'same', 'one', 'compressed',
    'reward', 'unstable', 'duplicate', 'misplaced', 'partial', 'complete', 'missing_start', 'still_active',
])
def test_pillow_preview_requires_its_own_title_conditions_and_start(pillow_ui, monkeypatch, bad):
    from tasks.explore.minigames import totem
    from tasks.map.world.world import DONE, FAILED

    ui, spec = pillow_ui
    ui.is_in_main.return_value = False
    ui.frames = 1 if bad == 'one' else 2
    if bad == 'same':
        ui.delta = 0
    if bad == 'compressed':
        ui.delta = 16
    shown = {pillow.MG_PILLOW_TITLE, pillow.MG_PILLOW_GOLD, pillow.MG_DRAWER_GOLD, pillow.MG_DRAWER_SILVER,
             pillow.MG_DRAWER_START}
    shown.discard({'title': pillow.MG_PILLOW_TITLE, 'gold': pillow.MG_PILLOW_GOLD,
                   'silver': pillow.MG_DRAWER_SILVER, 'start': pillow.MG_DRAWER_START}.get(bad))
    for reason, overlay in (('popup', pillow.POPUP_CONFIRM), ('paused', pillow.MG_TOTEM_PAUSED),
                            ('reward', pillow.GET_REWARD)):
        if bad == reason:
            shown.add(overlay)
    ui.appear.side_effect = lambda button: button in shown
    checks = {'complete': (308, 340, 372), 'partial': (372,), 'duplicate': (308, 308), 'misplaced': (320,)}

    def checked(*args, **kw):
        labels = (308,) if ui.index == 1 and bad == 'unstable' else checks.get(bad, ())
        return [SimpleNamespace(area=(835, y, 851, y+16)) for y in labels]

    ui.match_multi.side_effect = checked
    if bad in ('other_board', 'jp'):
        if bad == 'jp':
            monkeypatch.setattr(pillow, 'game_lang', lambda: 'jp')
        assert pillow.inspect_pillow(ui, minigame_spec(10220) if bad == 'other_board' else spec) is None
        ui.loop.assert_not_called()
        return
    ui._t16_start.return_value = True
    ui.appear_then_click.return_value = bad != 'missing_start'
    ui._mg_exit_unresolved = False
    ui.device.key_back.side_effect = lambda: setattr(ui.is_in_main, 'return_value', True)

    def play(*args):
        ui.is_in_main.return_value = bad != 'still_active'
        return FAILED

    solver = Mock(side_effect=play)
    monkeypatch.setattr(totem, 'play_totem', solver)
    assert runner.WorldMinigames.solve_t16_zuzanka_stack(ui, spec) == (DONE if bad == 'complete' else FAILED)
    assert solver.call_count == int(bad in (None, 'still_active'))
    assert ui.appear_then_click.call_count == int(bad in (None, 'missing_start', 'still_active'))
    if bad in ('partial', 'complete'):
        ui.device.key_back.assert_called_once()
    if bad == 'still_active':
        assert ui._mg_exit_unresolved
    ui.device.click.assert_not_called()
