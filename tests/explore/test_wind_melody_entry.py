"""PL10114. Keep the first flower in view without relaxing the lock or investigation checks."""
from types import SimpleNamespace

import pytest

from tasks.combat.field import FieldCombat
from tasks.explore.minigames import wind_melody as melody
from tests.explore.test_wind_melody import _image, _session


@pytest.mark.parametrize('bad', [
    None, 'grass', 'lock', 'late_lock', 'popup', 'combat', 'hurt', 'wild', 'special', 'gate', 'lost',
    'drift', 'no_badge', 'no_row', 'wrong_row', 'two_rows', 'one_row', 'frozen', 'replaced', 'expired',
])
def test_10114_reframe_the_second_pan_then_require_a_fresh_investigation_pair(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    origin = ui.minimap.position = (9.45, 713.73)
    ui.nav_height_here.return_value = 105.732
    ui.is_field_locked_on.side_effect = lambda: FieldCombat.is_field_locked_on(ui)
    ui.camera = 114.4
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(melody, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    follow = ui.loop.side_effect

    def turn(degree):
        if ui.joystick.camera_turn.call_count == 1:
            assert degree == -82.
            ui.camera = 354.6
            ui.minimap.position = (9.37, 713.76)
        else:
            # At 03:34:47 the nominal -33 degree drag rotated the actual
            # camera from 354.6 to 311.5. Model that response, then measure.
            assert -22. < degree < -16.
            ui.camera = 311.5 if bad == 'grass' else ui.camera + degree * 1.31
            ui.minimap.position = (9.41, 713.81)

    def frames(**kw):
        for i in range(6 if ui.loop.call_count == 1 else 2):
            clock.now += .7
            ui.number += 1
            image = ui.device.image = _image(ui.number, badge=not (bad == 'no_badge' and ui.number >= 7))
            if ui.number == 5 and bad == 'grass':
                # The ambiguous 173/576 gold pixels at the original aim
                # must still trip the real field guard.
                image[519:526, 819:843] = image[526, 819:824] = (220, 180, 95)
            if (ui.number == 5 and bad == 'lock') or (ui.number == 8 and bad == 'late_lock'):
                image[519:543, 819:843] = (250, 195, 40)
            if ui.number == 8:
                ui.appear.return_value = bad == 'popup'
                ui.is_field_combat.return_value = bad == 'combat'
                ui.hp_ratio.return_value = .95 if bad == 'hurt' else 1.
                ui.field_kibo_plates.return_value = [1] if bad == 'wild' else []
                ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
                ui.nav_gate_at.return_value = bad == 'gate'
                if bad == 'lost':
                    ui.minimap.plane = 101000
                if bad == 'drift':
                    ui.minimap.position = (9.11, 713.81)
                if bad == 'frozen':
                    ui.device.image = _image(7, badge=True)
            yield

    def rows(image):
        assert ui.number >= 7 and ui.joystick.camera_turn.call_count == 2
        if bad == 'no_row' or (bad == 'one_row' and ui.number == 8):
            return []
        if bad == 'wrong_row':
            ui.row.ocr_text = '调查记录'
        if ui.number == 8:
            if bad == 'replaced':
                ui.device.image = image.copy()
            if bad == 'expired':
                clock.now += 25.
        return [ui.row] * (2 if bad == 'two_rows' else 1)

    ui.joystick.camera_turn.side_effect = turn
    ui.loop.side_effect = frames
    monkeypatch.setattr(melody, '_rows', rows)
    prepared = melody.prepare(ui, spec, spec.pos, origin, ui.path)
    assert ui.joystick.camera_turn.call_count == 2
    if bad:
        assert prepared is None
        ui.device.click.assert_not_called()
    else:
        ui.device.click.assert_called_once_with('reread')
        ui.loop.side_effect = follow
        monkeypatch.setattr(melody, '_rows', lambda _: [])
        lit = prepared._lit(prepared.origin, 0)
        assert lit and 510. < melody._screen_x(lit, ui.path[0]) < 560.
    melody.walk_pulse.assert_not_called()
    ui.follower_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
