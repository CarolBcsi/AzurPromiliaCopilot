"""Verify the pause between a measured T23 return and any later controller input."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, scarecrow as sc, scarecrow_plate as plate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP


@pytest.mark.parametrize('point,score', [((998, 239), .686), ((1019, 238), .66), ((1042, 241), .711)])
def test_20393_meadow_plate_vetoes_even_the_first_two_weaker_frames(monkeypatch, point, score):
    spec = minigame_spec(20393)
    ui = Mock()
    ui.device.image = image = np.full((720, 1280, 3), (159, 126, 54), np.uint8)
    x, y = point
    image[y-2:y+2, x-2:x+3] = 217
    image[y:y+5, x-36:x-31] = 183
    ui.is_in_main.return_value = ui._mg_move_to.return_value = True
    ui.appear.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.is_field_combat.return_value = False
    ui.loop.side_effect = lambda **kwargs: range(2)
    pos = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui.minimap.position = pos[:2]
    monkeypatch.setattr(sc, '_position', lambda _: pos[:2])
    monkeypatch.setattr(sc, '_active', lambda _: False)
    monkeypatch.setattr(sc, '_close_plate', lambda _: False)
    monkeypatch.setattr(sc, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(runner, 'find_safe_interact_row', Mock(return_value=('调查', 'button')))

    def weak(frame, *, area, similarity):
        assert frame is image and area == (960, 208, 1082, 274) and similarity == .6
        return [SimpleNamespace(icon=point, similarity=score)]

    monkeypatch.setattr(plate, 'kibo_plates', weak)
    assert sc._start(ui, spec, pos) == SKIP
    assert not plate._blank(image, weak(image, area=(960, 208, 1082, 274), similarity=.6)[0], spec.id)
    runner.find_safe_interact_row.assert_not_called()
    ui.device.click.assert_not_called()
    ui.control_step.assert_not_called()


def _session(monkeypatch, pid):
    spec = minigame_spec(pid)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui = Mock()
    ui.now = 12.
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_auto_fighting.return_value = False
    ui.appear.side_effect = lambda obj, **kwargs: obj == sc.MG_SUBMAP_CHALLENGE_CHECK
    ui.hp_ratio.return_value = 1.
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.side_effect = lambda: [ui.plate] if ui.hit else []
    ui.hit = True
    centre, spot, colour = plate._FLASHES[pid]
    ui.plate = SimpleNamespace(icon=centre, similarity=.727 if pid == 20396 else .708)
    ui.device.image = np.full((720, 1280, 3), colour, np.uint8)
    ui.fix = SimpleNamespace(plane=101000, position=spot, camera=354., similarity=.976, inlier=.74, local=True)
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    monkeypatch.setattr(plate, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(sc, '_remaining', lambda _: 87. - ui.now)
    monkeypatch.setattr(sc, '_close_plate', lambda _: False)
    monkeypatch.setattr(sc, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(sc, 'boss_active_layer_ratio', lambda _: None)
    return ui, spec, anchor


@pytest.mark.parametrize('pid', [20395, 20396])
@pytest.mark.parametrize('bad', [
    'card', 'name', 'level', 'extra', 'special', 'close', 'score', 'moved', 'different_colour', 'hp', 'missing',
    'jp', 'start', 'no_clock', 'missed_return', 'stale_clock', 'late', 'frozen', 'one', 'clock', 'more',
    'second', 'lost', 'plane', 'wrong_layer', 'boss', 'mount', 'other_ui', 'no_hud', 'attack', None,
])
def test_only_two_new_clean_ticking_frames_can_end_the_pause(monkeypatch, pid, bad):
    ui, spec, anchor = _session(monkeypatch, pid)
    x, y = ui.plate.icon
    if bad == 'card':
        ui.device.image[y, x] = 202
    if bad == 'name':
        ui.device.image[y+14, x] = 220
    if bad == 'level':
        ui.device.image[y-2, x-14] = 176
    if bad == 'extra':
        ui.field_kibo_plates.side_effect = lambda: [ui.plate, ui.plate] if ui.hit else []
    if bad == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'close':
        monkeypatch.setattr(sc, '_close_plate', lambda _: True)
    if bad == 'score':
        ui.plate.similarity = .77
    if bad == 'moved':
        ui.plate.icon = (x + 5, y)
    if bad == 'different_colour':
        ui.device.image[:] = (122, 102, 125)
    if bad == 'missing':
        ui.field_kibo_plates.side_effect = lambda: []
    if bad == 'jp':
        monkeypatch.setattr(plate, 'game_lang', lambda: 'jp')
    if bad == 'wrong_layer':
        ui.fix.position = anchor[:2]
    if bad == 'clock':
        monkeypatch.setattr(sc, '_remaining', lambda _: 75.)

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            ui.now += 2. if bad == 'late' else .5
            ui.hit = bad == 'more' or (bad == 'second' and i)
            if bad != 'frozen':
                ui.device.image[270:366, 523:653] = 230 if i else 24
            if i:
                if bad == 'hp':
                    ui.hp_ratio.return_value = .7
                if bad == 'lost':
                    ui.fix.local = False
                if bad == 'plane':
                    ui.fix.plane = 100000
                if bad == 'boss':
                    monkeypatch.setattr(sc, 'boss_hp_ratio', lambda _: .5)
                if bad == 'mount':
                    ui.is_mounted.return_value = True
                if bad == 'other_ui':
                    ui.is_in_main.return_value = False
                if bad == 'no_hud':
                    ui.appear.side_effect = lambda *a, **kw: False
                if bad == 'attack':
                    ui.is_auto_fighting.return_value = True
            yield None

    ui.loop.side_effect = frames
    result = plate.wait_after_return(ui, spec, ui.fix, anchor, None if bad == 'start' else 87.,
                                     10. if bad == 'missed_return' else 11.6,
                                     None if bad == 'no_clock' else (5., 82.) if bad == 'stale_clock' else (10., 77.))
    assert result == ((13., 74.) if bad is None else None)
    ui.device.click.assert_not_called()
    ui.control_step.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'blocked', 'special', 'large', 'twice', 'interrupted', 'in_motion'])
def test_scarecrow_loop_discards_old_bars_and_holds_all_input_during_recheck(monkeypatch, bad):
    ui, spec, anchor = _session(monkeypatch, 20396)
    ui.is_combo.return_value = True
    ui.control_step.return_value = 'skill'
    ui.now = 0.
    ui.live = 'quiet'
    ui.hit = False
    events = ['bars', 'bars', 'bars', 'return', 'flash', 'bars', 'bars']
    if bad == 'twice':
        events += ['return', 'flash']
    if bad == 'interrupted':
        events = ['bars', 'bars', 'bars', 'return', 'quiet', 'flash']
    if bad != 'in_motion':
        # A first outside fix after the skill is no longer a return.
        # Hold the same position in two distinct frames before moving.
        events.insert(3, 'return')

    def loop(**kw):
        for event in events:
            ui.live = event
            ui.now += .5
            ui.hit = event == 'flash'
            ui.device.image[120:240, 460:540] = int(ui.now * 60) % 256
            ui.fix.position = plate._FLASHES[20396][1] if event in ('return', 'flash') else anchor[:2]
            yield None

    def recheck(*a):
        assert ui.hit and ui.control_release.called
        return None if bad == 'blocked' else (ui.now, 87. - ui.now)

    ui.loop.side_effect = loop
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'special' and ui.hit else None
    monkeypatch.setattr(sc, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(sc, '_start', lambda *args: 'triggered')
    monkeypatch.setattr(sc, '_active', lambda _: True)
    monkeypatch.setattr(sc, '_close_plate', lambda _: bad == 'large' and ui.hit)
    monkeypatch.setattr(sc, '_wave_bars', lambda _: ['bar'] if ui.live == 'bars' else [])
    monkeypatch.setattr(sc, '_wheat_pair', lambda _: [])
    monkeypatch.setattr(sc, '_return_step', Mock())
    monkeypatch.setattr(plate, 'wait_after_return', Mock(side_effect=recheck))
    assert sc.defend_scarecrow(ui, spec) == (FAILED if bad is None else SKIP)
    assert plate.wait_after_return.call_count == int(bad not in ('special', 'large', 'interrupted', 'in_motion'))
    if bad == 'in_motion':
        sc._return_step.assert_not_called()
    assert ui.control_step.call_count == (2 if bad in (None, 'twice') else 1)
    ui.device.click.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()
