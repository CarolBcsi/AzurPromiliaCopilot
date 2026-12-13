"""Reproduce the observed T03 wave and terrain transitions without private screenshots."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


def _playback(monkeypatch, pl, states):
    ui = Mock()
    spec = minigame_spec(pl)
    ui.device.image = None
    ui.chest_count = 0
    ui.is_in_main.return_value = True
    ui.appear.return_value = False
    ui.is_field_combat.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.minimap.position = spec.pos[:2]
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, similarity=.98, inlier=.82, camera=320.)
    ui.interact_until_gone.return_value = True
    ui.field_fight.return_value = 'win'
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = spec.pos[2]

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.minimap.position = target[:2]
        return True

    ui._mg_move_to.side_effect = move
    monkeypatch.setattr(camps, '_observe', Mock(side_effect=states))
    return ui, spec


@pytest.mark.parametrize('pl, index, expected', [(10096, 0, 109.34), (10047, 1, 155.44)])
def test_spawn_height_is_not_a_landing_layer(monkeypatch, pl, index, expected):
    ui, spec = _playback(monkeypatch, pl, [])
    spawn = camps._guards(spec)[index]
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    assert spawn[2] - reward[2] > 4.
    point = camps._wave_approach(ui, spec, spawn, reward, spec.pos[:2])
    assert point[:2] == spawn[:2] and point[2] == pytest.approx(expected, abs=.05)
    for unknown in (None, 130.):
        ui.nav_height_here.return_value = unknown
        assert camps._wave_approach(ui, spec, spawn, reward, spec.pos[:2]) is None


def test_10096_after_two_waves_returns_to_the_third_group_on_foot(monkeypatch):
    ui, spec = _playback(monkeypatch, 10096, [
        ('quiet', 2), ('quiet', 2), ('combat', 2), ('quiet', None), ('quiet', None),
    ])
    ui.minimap.position = (-82.78, 691.44)
    assert camps.clear_camp(ui, spec) == DONE
    first = ui._mg_move_to.call_args_list[0]
    assert first.args[1] == camps._guards(spec)[2]
    assert first.kwargs['speed'] == 'run' and first.kwargs['timeout'] == 18.
    ui.camera_set.assert_called_once_with(80., threshold=20, trials=2)
    ui.field_fight.assert_called_once()
    assert not ui.field_fight.call_args.kwargs['provoke']
    assert ui.chest_count == 1


def test_20129_rechecks_real_core_before_an_unconfirmed_wave(monkeypatch):
    ui, spec = _playback(monkeypatch, 20129, [('quiet', None)] * 4)
    ui.interact_until_gone.return_value = False
    assert camps.clear_camp(ui, spec) == FAILED
    core = spec.object_world_pos(spec.objects_by_tag('core')[0])
    assert ui._mg_move_to.call_args_list[0].args[1] == core
    assert all(c.args[1] not in camps._guards(spec) for c in ui._mg_move_to.call_args_list)
    ui.field_fight.assert_not_called()
    assert ui.chest_count == 0


def test_late_wave_can_resume_after_multiple_short_earlier_encounters(monkeypatch):
    ui, spec = _playback(monkeypatch, 20128, [
        ('combat', 0), ('combat', 0), ('combat', 1), ('combat', 1), ('combat', 2), ('quiet', None),
    ])
    ui.field_fight.side_effect = ('win', 'win', 'timeout', 'win', 'win')
    assert camps.clear_camp(ui, spec) == DONE
    assert ui.field_fight.call_count == 5
    assert all(not c.kwargs['provoke'] and c.kwargs['shiny_action'] == 'abort'
               for c in ui.field_fight.call_args_list)


@pytest.mark.parametrize('counts', [(1, 1, 1), (2, 1), (3,), (None,)])
def test_repeat_regression_and_lost_objective_do_not_authorise_combat(monkeypatch, counts):
    ui, spec = _playback(monkeypatch, 20127, [('combat', n) for n in counts])
    assert camps.clear_camp(ui, spec) == FAILED
    assert ui.field_fight.call_count == len(counts) - 1
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('source', ['plate', 'rare', 'large', 'popup'])
def test_t03_protection_rechecked_before_acting_on_observation(monkeypatch, source):
    ui, spec = _playback(monkeypatch, 20120, [('combat', 1)])
    if source == 'plate':
        ui.field_kibo_plates.return_value = [object()]
    elif source == 'rare':
        ui.field_special_kibo.return_value = ('shiny',)
    elif source == 'large':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    else:
        ui.appear.return_value = True
    assert camps.clear_camp(ui, spec) in (SKIP, FAILED)
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('bad', [
    {'position': None}, {'local': False}, {'plane': 100000}, {'position': (0., 0.)},
    {'similarity': .67}, {'inlier': .41},
])
def test_t03_matching_wave_is_not_enough_outside_a_local_fix(monkeypatch, bad):
    ui, spec = _playback(monkeypatch, 20127, [('combat', 1)] * 2)
    fix = dict(position=spec.pos[:2], plane=spec.plane, local=True, similarity=.99, inlier=.8)
    ui.minimap.update.side_effect = None
    ui.minimap.update.return_value = SimpleNamespace(**{**fix, **bad})
    assert camps.clear_camp(ui, spec) == FAILED
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui._mg_move_to.assert_not_called()


def test_t03_global_relocalisation_must_recheck_the_objective(monkeypatch):
    ui, spec = _playback(monkeypatch, 20128, [('combat', 1), ('combat', None)])
    ui.minimap.update.side_effect = [
        SimpleNamespace(position=spec.pos[:2], plane=spec.plane, local=local, similarity=.99, inlier=.8)
        for local in (False, True)
    ]
    assert camps.clear_camp(ui, spec) == FAILED
    assert camps._observe.call_count == 2
    ui.field_fight.assert_not_called()


def test_t03_refreshes_special_kibo_census_after_the_latest_movement(monkeypatch):
    ui, spec = _playback(monkeypatch, 20127, [('combat', 1)])
    moved = (-163.14, 443.07)

    def fix(*args, **kwargs):
        ui.minimap.position = moved
        return SimpleNamespace(position=moved, local=True, plane=spec.plane, similarity=.988, inlier=.713)

    ui.minimap.update.side_effect = fix
    ui.field_special_kibo.side_effect = lambda: ('shiny',) if ui.minimap.position == moved else None
    assert camps.clear_camp(ui, spec) == SKIP
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()


def test_t03_wild_plate_on_return_stops_before_turning_towards_the_chest(monkeypatch):
    ui, spec = _playback(monkeypatch, 20127, [('quiet', 3)])
    ui.field_kibo_plates.side_effect = lambda: [object()] if ui._mg_move_to.called else []
    assert camps.clear_camp(ui, spec) == SKIP
    ui._mg_face_nearby.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def _grey_field(monkeypatch, frames, *, frozen=False):
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button, **kw: button == camps.MG_SUBMAP_CHALLENGE_CHECK
    ui.is_combo.return_value = True
    ui.is_auto_fighting.return_value = False
    ui.field_special_kibo.return_value = None
    ui.device.image = np.full((720, 1280, 3), (77, 97, 124), dtype=np.uint8)
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', Mock(return_value='1'))
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', Mock(return_value='3'))

    def replay(**kw):
        for i, risk in enumerate(frames):
            if not frozen:
                ui.device.image[76, 158] = i
            plate = SimpleNamespace(icon=(262, 201), similarity=.72)
            ui.field_kibo_plates.return_value = [] if risk is None else [plate]
            if risk == 'strong':
                plate.similarity = .89
            elif risk == 'multiple':
                ui.field_kibo_plates.return_value = [plate, plate]
            elif risk == 'cyan':
                ui.device.image[201, 262] = (56, 156, 210)
            elif risk == 'glyph':
                ui.device.image[201, 262] = 241
            elif risk == 'special':
                ui.field_special_kibo.return_value = ('shiny',)
            elif risk == 'large':
                monkeypatch.setattr(camps, '_close_plate', lambda _: True)
            yield i

    ui.loop.side_effect = replay
    return ui


@pytest.mark.parametrize('hazard', ['special', 'strong', 'glyph', 'cyan', 'multiple', 'large'])
def test_t03_real_or_ambiguous_plate_during_the_clear_window_cancels_the_stop(monkeypatch, hazard):
    ui = _grey_field(monkeypatch, ['speck', None, hazard] + [None] * 5)
    assert camps._observe(ui, 3) == (SKIP, None)
    camps.OCR_WAVE_CURRENT.ocr_single_line.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.camera_set.assert_not_called()


@pytest.mark.parametrize('frames, frozen', [
    (['speck'] * 7, False), (['speck'] + [None] * 7, True),
    (['speck'] + [None] * 4, False), (['speck', None, None, 'speck', None, None, None], False),
])
def test_t03_a_transient_or_frozen_plate_never_authorizes_input(monkeypatch, frames, frozen):
    ui = _grey_field(monkeypatch, frames, frozen=frozen)
    assert camps._observe(ui, 3) == (SKIP, None)
    ui.field_fight.assert_not_called()
    ui.camera_set.assert_not_called()


def test_t03_20127_wait_for_three_fresh_clean_frames_then_two_new_wave_reads(monkeypatch):
    ui = _grey_field(monkeypatch, ['speck'] + [None] * 5)
    assert camps._observe(ui, 3) == ('combat', 1)
    assert ui.field_special_kibo.call_count == ui.field_kibo_plates.call_count == 6
    assert camps.OCR_WAVE_CURRENT.ocr_single_line.call_count == 2
    ui.field_fight.assert_not_called()
    ui.camera_set.assert_not_called()


@pytest.mark.parametrize('bad', ['glyph', 'partial', 'contrast', 'no_combo', 'strong', 'special', None])
def test_t03_20128_blue_effect_never_permits_action_on_a_suspect_frame(monkeypatch, bad):
    ui = _grey_field(monkeypatch, [])
    tile = ui.device.image[222:247, 383:408]
    tile[:18] = (76, 103, 158)
    ui.field_kibo_plates.return_value = [SimpleNamespace(icon=(395, 234), similarity=.86 if bad == 'strong' else .70)]
    if bad == 'glyph':
        tile[12, 12] = 241
    elif bad == 'partial':
        tile[:8] = (77, 97, 124)
    elif bad == 'contrast':
        tile[:8, :, 2] += 18
    elif bad == 'no_combo':
        ui.is_combo.return_value = False
    elif bad == 'special':
        ui.field_special_kibo.return_value = ('shiny',)
    assert camps._purification_guard(ui) == (SKIP if bad else 'wait')
    ui.field_fight.assert_not_called()
    ui.camera_set.assert_not_called()


@pytest.mark.parametrize('status', [DONE, SKIP, FAILED])
def test_t03_20120_empty_core_requires_a_real_completion_tick(monkeypatch, status):
    ui, spec = _playback(monkeypatch, 20120, [('quiet', None), ('quiet', None)])
    ui.minimap.position = (1066.55, 1137.20)
    ui._mg_is_challenge_hud.return_value = False
    ui.interact_until_gone.return_value = False
    ui.interact_rows.return_value = []
    probe = Mock(return_value=status)
    monkeypatch.setattr(camps, '_quiet_reentry', probe)
    assert camps.clear_camp(ui, spec) == status
    probe.assert_called_once()
    ui.field_fight.assert_not_called()
    assert not ui.chest_count


@pytest.mark.parametrize('block', ['wave', 'previous_wave', 'combat', 'chest'])
def test_t03_no_marker_probe_on_a_live_or_interrupted_objective(monkeypatch, block):
    states = [('quiet', None), ('quiet', None)]
    if block == 'previous_wave':
        states.insert(0, ('quiet', 1))
    if block == 'combat':
        states.insert(0, ('combat', 1))
    ui, spec = _playback(monkeypatch, 20120, states)
    ui._mg_is_challenge_hud.return_value = block == 'wave'
    ui.interact_until_gone.return_value = False
    ui.interact_rows.return_value = [object()] if block == 'chest' else []
    probe = Mock(return_value=DONE)
    monkeypatch.setattr(camps, '_quiet_reentry', probe)
    assert camps.clear_camp(ui, spec) == FAILED
    probe.assert_not_called()
    assert not ui.chest_count
