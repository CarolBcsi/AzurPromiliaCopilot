"""Recheck PL20294's chest after a weak, featureless plate hit. No saved game frames."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.kibo.plate import KiboPlate
from tasks.map.keywords import WorldInteraction_23, WorldInteraction_24
from tasks.map.world.world import DONE, FAILED, SKIP


def _session(monkeypatch, bad=None):
    spec = minigame_spec(20284 if bad == 'other' else 20294)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui = Mock()
    ui.chest_count = 0
    ui.device.image = np.full((720, 1280, 3), (105, 117, 126), np.uint8)
    ui.minimap.position = camps._guards(spec)[0][:2]
    ui.field_fight.return_value = 'none' if bad == 'no_win' else 'win'
    ui.interact_until_gone.return_value = bad != 'stays'
    signal = KiboPlate((309, 460), .76 if bad == 'strong' else .722)
    ui.phase = 'fight'
    ui.readings = []

    def frames(**kw):
        if ui.phase == 'fight':
            yield from range(2)
            return
        if ui.phase == 'arrival':
            ui.phase = 'signal'
            yield None
            return
        assert ui.phase == 'signal' and kw['skip_first'] is False
        for i in range(1 if bad == 'one' else 2):
            ui.phase = ('first', 'second')[i]
            ui.device.image[60:100, 150:190] = 32 if bad in ('frozen', 'noise') else 32 + 48 * i
            if bad == 'noise' and i:
                ui.device.image[60:100, 150:190] += 5
                ui.device.image[60, 150] = 80
            yield None

    def move(plane, target, **kw):
        assert target == reward and not kw['allow_fly']
        ui.phase = 'arrival'
        ui.minimap.position = reward[:2]
        return True

    def plates():
        if ui.phase == 'signal':
            return [signal] * (2 if bad == 'two' else 1)
        if (bad == 'arrival' and ui.phase == 'arrival') or (bad == 'again' and ui.phase == 'second'):
            return [signal]
        return []

    def update(*a, **kw):
        last = ui.phase == 'second'
        position = ui.minimap.position
        if last and bad in ('far', 'drift'):
            position = (reward[0] + (2. if bad == 'far' else .5), reward[1])
        return SimpleNamespace(position=position, plane=100000 if last and bad == 'plane' else spec.plane,
                               local=not (last and bad == 'global'), similarity=.93, inlier=.73)

    def rows(keyword):
        assert keyword == camps.CHEST_INTERACTIONS
        ui.readings.append(ui.phase)
        if ui.phase == 'arrival' and bad == 'no_row':
            return []
        last = ui.phase == 'second'
        row = SimpleNamespace(matched_keyword=WorldInteraction_24 if last and bad == 'changed' else WorldInteraction_23,
                              ocr_text='开启' if last and bad == 'text' else '开启宝箱',
                              center=(822, 365) if last and bad == 'row_drift' else (809, 365))
        return [row] * (2 if last and bad == 'ambiguous' else 1)

    ui.loop.side_effect = frames
    ui._mg_move_to.side_effect = move
    ui.minimap.update.side_effect = update
    ui.interact_rows.side_effect = rows
    ui.field_kibo_plates.side_effect = plates
    ui.field_special_kibo.side_effect = lambda: 'special' if bad == 'special' and ui.phase == 'second' else None
    ui.is_in_main.return_value = True
    ui._mg_is_challenge_hud.return_value = ui.is_combo.return_value = False
    ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui.appear.side_effect = lambda *a, **k: bad == 'popup' and ui.phase == 'second'
    ui.is_auto_fighting.side_effect = lambda: not ui.field_fight.called
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.phase == 'second'
    monkeypatch.setattr(camps, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [1] if bad == 'bars' and ui.phase == 'second' else [])
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'close' and ui.phase == 'second')
    return ui, spec


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'noise', 'again', 'special', 'close', 'popup', 'combat', 'bars', 'far', 'drift', 'plane', 'global',
    'changed', 'text', 'row_drift', 'ambiguous', 'two', 'strong', 'no_win', 'other', 'jp', 'arrival', 'no_row',
    'stays', None,
])
def test_20294_only_two_new_clean_frames_can_retry_the_verified_chest(monkeypatch, bad):
    ui, spec = _session(monkeypatch, bad)
    expected = DONE if bad is None else FAILED if bad == 'stays' else SKIP
    assert camps.clear_camp(ui, spec) == expected
    assert 'signal' not in ui.readings
    ui.field_fight.assert_called_once()
    ui._mg_move_to.assert_called_once()
    if bad != 'no_row':
        ui._mg_face_nearby.assert_not_called()
    assert ui.chest_count == int(expected == DONE)
    if bad in (None, 'stays'):
        assert ui.readings == ['arrival', 'first', 'second']
        ui.interact_until_gone.assert_called_once_with(camps.CHEST_INTERACTIONS, wait=1., taps=1, settle=.6)
    else:
        ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('feature', ['glyph', 'level', 'rim', 'pattern', 'real_icon'])
def test_20294_never_rechecks_a_plate_with_a_glyph_rim_or_label(monkeypatch, feature):
    ui, spec = _session(monkeypatch)
    image = ui.device.image
    if feature == 'glyph':
        image[460, 309] = 220
    elif feature == 'level':
        image[460, 275] = 210
    elif feature == 'rim':
        image[450, 309] = (48, 132, 186)
    elif feature == 'pattern':
        image[452:460, 301:317] = 50
    else:
        image[452:468, 301:317] = camps.get_button(camps.KIBO_PLATE_ICON).templates[0].image
    assert camps.clear_camp(ui, spec) == SKIP
    assert ui.readings == ['arrival']
    ui.interact_until_gone.assert_not_called()
