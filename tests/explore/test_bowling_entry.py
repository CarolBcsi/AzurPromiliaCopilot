"""PL20203: the sign is solid and stands twelve metres away from the route marker."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import bowling, camps, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


@pytest.mark.parametrize('bad', [
    'one', 'missing', 'changed', 'ambiguous', 'far', 'east', 'wrong_plane', 'global', 'weak', 'first_drift',
    'stale_arrival', 'late_drift', 'mounted', 'flying', 'combat', 'wild', 'large', 'special', 'popup', 'overlay',
    'gate', 'height', 'late_wild', 'late_gate', 'already_there', None,
])
def test_20203_uses_western_launch_side_and_two_exact_transformation_rows(monkeypatch, bad):
    spec = minigame_spec(20203)
    entrance = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    assert entrance == (393.838, 289.987, 202.298)
    start = (398.87, 301.29)
    stand = (393.23, 290.48)
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.position = {'east': (394.07, 289.72), 'far': (404.11, 295.44), 'already_there': stand}.get(bad, start)
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.side_effect = lambda *a: bad == 'late_gate' and ui._mg_move_to.call_count == 2
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui._has_nav_context.return_value = ui.is_in_main.return_value = True
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_mounted.return_value = bad == 'mounted'
    ui.is_flying.return_value = bad == 'flying'
    ui._mg_is_challenge_hud.return_value = bad == 'overlay'
    ui.appear.return_value = bad == 'popup'
    ui.field_special_kibo.return_value = ('special',) if bad == 'special' else None
    ocr = Mock()
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' or (bad == 'late_wild' and ocr.called) else []
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'large')
    if bad == 'height':
        monkeypatch.setattr('tasks.explore.minigames.cage_route._floor', lambda *a: 210.)
    ui.loop.side_effect = lambda **kw: range(1 if bad == 'one' and kw.get('timeout') == (5., 3) else 2)

    def fix(*a, **k):
        pos = ui.minimap.position
        if bad == 'late_drift' and ocr.called:
            pos = (393.55, 290.56)
        return SimpleNamespace(position=pos, local=bad != 'global', similarity=.55 if bad == 'weak' else .98,
                               inlier=.71, plane=100000 if bad == 'wrong_plane' else 101000)

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly'] and kw['speed'] == 'walk'
        if ui._mg_move_to.call_count == 1:
            ui.minimap.position = (404.11, 295.44) if bad == 'first_drift' else target[:2]
            return True
        ui.minimap.position = (394.07, 289.72) if bad == 'stale_arrival' else target[:2]
        return bad == 'stale_arrival'  # W timed out, but two fresh local fixes confirmed the row.

    def read(_):
        text = '奇波变身详情' if bad == 'changed' and ocr.call_count > 1 else '奇波变身'
        row = SimpleNamespace(ocr_text=text, center=(825, 364), button='transform')
        return [row] * (0 if bad == 'missing' else 2 if bad == 'ambiguous' else 1)

    ui.minimap.update.side_effect = fix
    ui._mg_move_to.side_effect = move
    ocr.side_effect = read
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', ocr)
    result = bowling._enter(ui, spec, entrance, 202.82)
    assert result is (bad in (None, 'already_there'))
    if result:
        ui.device.click.assert_called_once_with('transform')
    else:
        ui.device.click.assert_not_called()
    if bad is None:
        assert [c.args[1][:2] for c in ui._mg_move_to.call_args_list] == [(394.1, 293.8), stand]
    if bad in ('east', 'far', 'gate', 'height', 'already_there', 'special', 'wild'):
        ui._mg_move_to.assert_not_called()
    ui.camera_set.assert_not_called()
    ui._mg_trigger_prompt.assert_not_called()
    ui.device.touch.down.assert_not_called()


def test_20203_jp_keeps_the_standard_entrance(monkeypatch):
    spec = minigame_spec(20203)
    entrance = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.is_field_combat.return_value = ui.appear.return_value = False
    ui._mg_trigger_prompt.return_value = 'キボ変身'
    monkeypatch.setattr(bowling, 'game_lang', lambda: 'jp')
    monkeypatch.setattr(bowling, '_pasture_entry', lambda *a: pytest.fail('must not change the JP route'))
    assert bowling._enter(ui, spec, entrance, 202.82)
    assert ui._mg_move_to.call_args.args[1] == entrance
