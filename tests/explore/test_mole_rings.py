"""Two independently measured empty rings may authorize a short walk, never a strike."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION, MG_MOLE_RING, MG_MOLE_SHADED_RING
from module.base.button import get_button
from tasks.explore.minigames import mole, mole_rings
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_minigame_mole import _playback


def _scene(tick, centres=((426, 374), (709, 375))):
    image = np.full((720, 1280, 3), (105, 92, 63), np.uint8)
    tile = get_button(MG_MOLE_SHADED_RING).templates[0].image
    for x, y in centres:
        image[y-21:y+21, x-44:x+45] = tile
    image[245:280, 475:520] = tick
    return image


@pytest.fixture
def plaza(monkeypatch):
    visible = mole._visible_hole
    ui, spec, _, fix = _playback(monkeypatch, [0] * 4)
    monkeypatch.setattr(mole, '_visible_hole', visible)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    ui._mole_sign_read = spec.id
    ui.device.image = _scene(0)
    ui.nav_walk = lambda _: load_walk(spec.plane)
    ui.nav_gate_at = lambda *a: False
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: 1.
    ui.is_auto_fighting = ui.is_combo = lambda: False
    fix.position = (-215.56, -575.68)
    fix.local, fix.plane, fix.camera = True, spec.plane, 4.9
    monkeypatch.setattr(mole_rings, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    return ui, spec, fix, holes


def test_12055_exact_rim_pair_still_cannot_identify_a_target(plaza):
    ui, spec, fix, holes = plaza
    a = mole_rings.paired_rings(ui, spec, fix, holes)
    assert a.point == holes[3] and a.other == holes[4]
    assert not a.follows(None)
    assert not a.follows(a)
    assert not a.follows(replace(a, sample=a.sample + 1))
    ui.device.image = _scene(80)
    b = mole_rings.paired_rings(ui, spec, fix, holes)
    assert b.follows(a)
    assert not b.follows(replace(a, other=holes[2]))
    assert not b.follows(replace(a, centres=((420, 374), (709, 375))))
    assert not mole.mole_targets(ui.device.image)
    assert mole._visible_hole(ui.device.image, fix, holes, spec) is None


@pytest.mark.parametrize('bad', [
    None, 'left', 'right', 'original', 'shift', 'skew', 'frozen', 'heading', 'weak', 'floor', 'lock',
    'other', 'owner', 'sunlit', 'old_pair', 'single', 'expired', 'rare', 'wild', 'hp', 'combat', 'bar',
    'gate', 'water', 'progress', 'local', 'jp', 'position',
])
def test_015223_east_side_needs_a_new_empty_pair_before_the_first_step(plaza, monkeypatch, clock, bad):
    ui, spec, fix, holes = plaza
    fix.position = (-214.96, -575.66)
    fix.camera, fix.similarity, fix.inlier = 359.1, .974, .656
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=clock.perf_counter))
    monkeypatch.setattr(mole, '_wait_plaza_clear', lambda *args: False)
    if bad == 'heading':
        fix.camera = 27.3
    if bad == 'weak':
        fix.inlier = .5
    if bad == 'local':
        fix.local = False
    if bad == 'position':
        fix.position = (-214.7, -575.66)
    if bad == 'lock':
        ui.is_field_locked_on = lambda: True
    if bad == 'other':
        spec = minigame_spec(12056)
    if bad == 'owner':
        ui._mole_sign_read = None
    if bad == 'floor':
        monkeypatch.setattr(mole_rings, '_floor', lambda *a: 132.)
    if bad == 'rare':
        ui.field_special_kibo = lambda: 'special' if ui.index else None
    if bad == 'wild':
        ui.field_kibo_plates = lambda: [object()] if ui.index else []
    if bad == 'hp':
        ui.hp_ratio = lambda: .75
    if bad == 'combat':
        ui.is_field_combat = lambda: True
    if bad == 'bar':
        monkeypatch.setattr(mole, 'enemy_bars', lambda _: [object()])
    if bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    if bad == 'water':
        monkeypatch.setattr(mole, '_level_walk', lambda *args: False)
    if bad == 'jp':
        monkeypatch.setattr(mole_rings, 'game_lang', lambda: 'jp')

    def frames(**kw):
        for ui.index in range(1 if bad == 'single' else 2):
            clock.tick(2.1 if bad == 'expired' else .67)
            ui.score = 1 if bad == 'progress' else 0
            left, right = (390, 375), (677-ui.index, 375)
            if bad == 'shift':
                left, right = (397, 375), (683, 375)
            if bad == 'skew':
                left = (390, 371)
            if bad == 'original' or (bad == 'old_pair' and not ui.index):
                left, right = (426, 374), (709, 375)
            if bad == 'frozen':
                right = (676, 375)
            centres = (left,) if bad == 'right' else (right,) if bad == 'left' else (left, right)
            tick = 0 if bad == 'frozen' else ui.index * 60
            ui.device.image = _noon(tick) if bad == 'sunlit' else _scene(tick, centres)
            yield

    # Isolate the paired-rim path from the ordinary single-ring reader.
    monkeypatch.setattr(mole, '_front_ring', lambda *a: None)
    ui.loop = frames
    assert mole._play(ui, spec, holes) in (FAILED, SKIP)
    if bad is None:
        mole.walk_pulse.assert_called_once_with(ui.device, pytest.approx(-349.8, abs=.2), 1450)
    else:
        mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    'one', 'three', 'shift', 'row', 'wrong_heading', 'wrong_depth', 'blocked_left', 'blocked_right', 'empty',
    'other', 'missing_sign', 'jp', 'position', 'global', 'weak', 'plane', 'unknown_camera', 'holes',
    'locked', 'low_hp', 'auto', 'combo', 'wall', 'gate', 'water', 'cliff', 'missing_mesh',
])
def test_12055_both_rims_and_the_ground_must_be_verified(plaza, monkeypatch, bad):
    ui, spec, fix, holes = plaza
    if bad == 'one':
        ui.device.image = _scene(0, ((709, 375),))
    elif bad == 'three':
        ui.device.image = _scene(0, ((426, 374), (570, 374), (709, 375)))
    elif bad == 'shift':
        ui.device.image = _scene(0, ((460, 374), (709, 375)))
    elif bad == 'row':
        ui.device.image = _scene(0, ((426, 366), (709, 375)))
    elif bad == 'wrong_heading':
        fix.camera = 21.
    elif bad == 'wrong_depth':
        ui.device.image = _scene(0, ((426, 358), (709, 359)))
    elif bad in ('blocked_left', 'blocked_right'):
        x = 426 if bad == 'blocked_left' else 709
        ui.device.image[364:383, x-19:x+18] = (59, 52, 33)
    elif bad == 'empty':
        ui.device.image = None
    elif bad == 'other':
        spec = minigame_spec(12056)
    elif bad == 'missing_sign':
        ui._mole_sign_read = None
    elif bad == 'jp':
        monkeypatch.setattr(mole_rings, 'game_lang', lambda: 'jp')
    elif bad == 'position':
        fix.position = (-214.55, -575.68)
    elif bad == 'global':
        fix.local = False
    elif bad == 'weak':
        fix.inlier = .3
    elif bad == 'plane':
        fix.plane = 101000
    elif bad == 'unknown_camera':
        fix.camera = None
    elif bad == 'holes':
        holes.pop()
    elif bad == 'locked':
        ui.is_field_locked_on = lambda: True
    elif bad == 'low_hp':
        ui.hp_ratio = lambda: .89
    elif bad == 'auto':
        ui.is_auto_fighting = lambda: True
    elif bad == 'combo':
        ui.is_combo = lambda: True
    elif bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    elif bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    elif bad == 'water':
        walk = ui.nav_walk(spec.plane)
        monkeypatch.setattr(walk, 'line', lambda *a: SimpleNamespace(water=.3, steep=0., is_blocked=False))
    elif bad == 'cliff':
        monkeypatch.setattr(mole_rings, '_floor', lambda *a: 130.)
    else:
        ui.nav_walk = lambda _: None
    assert mole_rings.paired_rings(ui, spec, fix, holes) is None
    ui.field_attack.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'frozen', 'one', 'ordinary', 'dry_strip', 'stale', 'plate'])
def test_only_first_step_can_use_the_new_pair(plaza, monkeypatch, bad):
    ui, spec, fix, holes = plaza
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(mole, '_visible_hole', lambda *a: None)
    monkeypatch.setattr(mole, '_front_ring', lambda *a: holes[3] if bad == 'ordinary' and ui.index == 1 else None)
    if bad == 'dry_strip':
        monkeypatch.setattr(mole, '_level_walk', lambda *a: False)
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [object()] if ui.index > 0 else []
    see = Mock(wraps=mole_rings.paired_rings)
    monkeypatch.setattr(mole_rings, 'paired_rings', see)
    follow = Mock(return_value=False)
    monkeypatch.setattr(mole, '_follow_ring', follow)

    def frames(**kw):
        for i in range(1 if bad == 'one' else 4 if not bad else 2):
            ui.index = i
            ui.score = 0
            clock.now += 2.5 if bad == 'stale' else .65
            ui.device.image = _scene(30 if bad == 'frozen' else i * 60)
            if mole.walk_pulse.called:
                fix.position = (-215.18, -573.82)
            yield None

    ui.loop = frames
    result = mole._play(ui, spec, holes)
    if not bad:
        assert result == FAILED
        assert see.call_count == 2 and follow.call_count == 2
        mole.walk_pulse.assert_called_once_with(ui.device, pytest.approx(9.7, abs=.2), 1450)
    else:
        mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _noon(tick):
    """Rebuild the two 12:22 rim profiles from the existing stamp, without storing a game frame."""
    image = _scene(tick, centres=())
    stamp = get_button(MG_MOLE_SHADED_RING).templates[0].image
    for x, y, offset in ((432, 378, 16), (715, 381, 32)):
        tile = image[y-21:y+21, x-44:x+45]
        tile[:26, 56:] = stamp[:26, 56:]
        tile[29:34, 42+offset:47+offset] = 225
        for i, level in enumerate((165, 175, 150, 135, 110, 90, 105, 132)):
            tile[5*i:5*i+5, 28:58] = (level+28, level, level-62)
    return image


@pytest.mark.parametrize('bad', [
    None, 'left_mound', 'right_mound', 'no_shadow', 'missing', 'duplicate', 'mirror', 'off_axis',
    'frozen', 'stale', 'plate', 'lock', 'sign', 'weak', 'other_plane', 'third', 'incomplete', 'mixed',
])
def test_122255_sunlit_rims_guide_one_step_only(plaza, monkeypatch, bad):
    ui, spec, fix, holes = plaza
    fix.position, fix.camera = (-215.11, -575.55), 358.6
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [object()] if clock.now > 1. else []
    if bad == 'lock':
        ui.is_field_locked_on = lambda: True
        monkeypatch.setattr(mole, '_wait_plaza_clear', lambda *a: False)
    if bad == 'sign':
        ui._mole_sign_read = None
    if bad == 'weak':
        fix.inlier = .39
    if bad == 'other_plane':
        fix.plane = 101000
    if bad == 'off_axis':
        fix.camera = 9.

    def frames(**kw):
        for i in range(1 if bad == 'incomplete' else 2 if bad else 4):
            ui.score = 0
            clock.now += 2.4 if bad == 'stale' else .65
            image = ui.device.image = _noon(0 if bad == 'frozen' else i * 60)
            if bad in ('left_mound', 'right_mound'):
                x, y = (432, 378) if bad == 'left_mound' else (715, 381)
                image[y-21:y+1, x-12:x+12] = (82, 55, 39)
            elif bad == 'no_shadow':
                image[384:390, 699:729] = (195, 164, 120)
            elif bad == 'missing':
                image[385:395, 441:458] = (105, 92, 63)
            elif bad == 'duplicate':
                image[360:402, 671:760] = image[357:399, 388:477]
            elif bad == 'mirror':
                image[357:399, 388:477] = image[360:402, 671:760]
            elif bad == 'third':
                image[357:399, 525:614] = image[357:399, 388:477]
            elif bad == 'mixed' and i:
                ui.device.image = _scene(60, ((432, 378), (715, 381)))
            yield None

    ui.loop = frames
    mole._play(ui, spec, holes)
    if not bad:
        mole.walk_pulse.assert_called_once()
        _, heading, duration = mole.walk_pulse.call_args.args
        assert heading % 360. == pytest.approx(12.2, abs=.2)
        assert duration == 1450
    else:
        mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _exposure(i, bad):
    image = _noon(60 * i)
    if bad == 'mixed' and not i:
        return image
    image[355:402, 660:770] = (121, 102, 62)
    if bad == 'missing_rim':
        image[357:399, 388:477] = (105, 92, 63)
    if bad == 'no_third':
        image[385:395, 441:458] = (105, 92, 63)
    for button, x, y in (
        (MG_MOLE_QUESTION, 741 if bad == 'still_question' else 741 + 2 * i, 308),
        (MG_MOLE_MOUND, 713 if bad == 'still_body' else 713 + 2 * i, 359),
    ):
        if button == MG_MOLE_QUESTION and bad == 'no_question' or button == MG_MOLE_MOUND and bad == 'no_mound':
            continue
        tile = cv2.resize(get_button(button).templates[-1].image, None, fx=1.5, fy=1.5)
        if button == MG_MOLE_QUESTION and bad == 'wrong_colour':
            tile = tile[:, :, ::-1]
        if button == MG_MOLE_MOUND and bad == 'decoy':
            tile[:] = (75, 181, 38)
        h, w = tile.shape[:2]
        u, v = x - w // 2, y - h // 2
        image[v:v+h, u:u+w] = tile
    return image


@pytest.mark.parametrize('padding', [0, 1, 13, 64])
@pytest.mark.parametrize('scene', ['sunlit', 'exposed'])
def test_sunlit_ring_locations_do_not_depend_on_image_alignment(padding, scene):
    source = _noon(0) if scene == 'sunlit' else _exposure(0, None)
    frame = np.zeros((720, 1280 + padding, 3), np.uint8)[:, padding:]
    frame[:] = source
    expected = ((432, 378), (715, 381) if scene == 'sunlit' else (714, 380))
    assert mole_rings._sunlit_pair(frame) == (expected, scene)


@pytest.mark.parametrize('bad', [
    None, 'missing_rim', 'no_third', 'no_mound', 'no_question', 'wrong_colour', 'decoy', 'mixed', 'unsafe',
    'still_question', 'still_body', 'close',
])
def test_122255_distant_exposure_requires_two_moving_parts_and_other_rim(plaza, monkeypatch, bad):
    ui, spec, fix, holes = plaza
    fix.position, fix.camera = (-215.11, -575.55), 358.6
    if bad == 'close':
        fix.position = (-214.51, -571.35)
    if bad == 'unsafe':
        ui.nav_gate_at = lambda *a: True
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now))

    def frames(**kw):
        for i in range(2):
            ui.score = 0
            clock.now += .65
            ui.device.image = _exposure(i, bad)
            if not bad:
                pair = mole_rings.paired_rings(ui, spec, fix, holes)
                assert pair is not None, (mole_rings._empty_pair(ui.device.image),
                                          mole_rings._sunlit_pair(ui.device.image))
                assert pair.source == 'exposed' and pair.point == holes[3] and pair.other == holes[4]
                assert mole._visible_hole(ui.device.image, fix, holes, spec) is None
            yield None

    ui.loop = frames
    mole._play(ui, spec, holes)
    if not bad:
        mole.walk_pulse.assert_called_once()
    else:
        mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _east_exposure(i, bad=None):
    """Rebuild the 03:14 sighting at the scale of the 46 px sunlit stamp."""
    image = np.full((720, 1280, 3), (207, 165, 102), np.uint8)
    if bad != 'no_rim':
        image[346:388, 472:561] = _noon(0)[357:399, 388:477]
    if bad == 'blocked':
        image[346:365, 500:530] = (84, 55, 39)
    if bad == 'no_bead':
        image[374:385, 525:546] = (105, 92, 63)
    if bad == 'duplicate':
        image[346:388, 590:679] = image[346:388, 472:561]
    for asset, x, y, scale in (
        (MG_MOLE_QUESTION, 827, 305, 1.55),
        (MG_MOLE_MOUND, 795, 356, 1.45),
    ):
        question = asset == MG_MOLE_QUESTION
        if bad == ('no_question' if question else 'no_body'):
            continue
        if bad != ('still_question' if question else 'still_body'):
            x += i * 2
        if question and bad == 'offset':
            x -= 12
        if not question and bad == 'scale':
            scale = 1.
        tile = cv2.resize(get_button(asset).templates[-1].image, None, fx=scale, fy=scale)
        if question and bad == 'gray':
            tile = cv2.cvtColor(cv2.cvtColor(tile, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
        if not question and bad == 'decoy':
            tile = tile[:, :, ::-1]
        h, w = tile.shape[:2]
        image[y-h//2:y-h//2+h, x-w//2:x-w//2+w] = tile
    return image


@pytest.mark.parametrize('bad', [
    None, 'no_rim', 'no_bead', 'blocked', 'duplicate', 'no_question', 'no_body', 'gray', 'offset', 'decoy', 'scale',
])
def test_0314_east_mound_needs_its_own_gold_glyph_and_a_separate_empty_hole(plaza, bad):
    ui, spec, fix, holes = plaza
    fix.position, fix.camera = (-214.91, -575.72), 351.5
    ui.device.image = _east_exposure(0, bad)
    pair = mole_rings.paired_rings(ui, spec, fix, holes)
    if bad:
        assert pair is None
    else:
        assert pair.point == holes[3] and pair.other == holes[4]
        assert pair.source == 'east_exposed'
        assert mole._visible_hole(ui.device.image, fix, holes, spec) is None
        assert not pair.follows(pair)
        assert mole_rings._east_exposure(ui.device.image, 2.1) is None
        assert mole_rings._east_exposure(ui.device.image, 9.5) is None


@pytest.mark.parametrize('bad', [
    None, 'single', 'still_question', 'still_body', 'frozen', 'stale', 'other_view', 'yaw', 'position', 'weak',
    'sign', 'locked', 'wet', 'special', 'wild', 'dialog', 'score',
])
def test_0314_east_mound_can_only_stage_one_short_step(plaza, monkeypatch, clock, bad):
    ui, spec, fix, holes = plaza
    fix.position, fix.camera = (-214.91, -575.72), 351.5
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=clock.perf_counter))
    if bad == 'yaw':
        fix.camera = 359.
    if bad == 'position':
        fix.position = (-214.51, -571.35)
    if bad == 'weak':
        fix.inlier = .52
    if bad == 'sign':
        ui._mole_sign_read = None
    if bad == 'locked':
        ui.is_field_locked_on = lambda: True
        monkeypatch.setattr(mole, '_wait_plaza_clear', lambda *args: False)
    if bad == 'wet':
        monkeypatch.setattr(mole, '_level_walk', lambda *args: False)
    if bad == 'special':
        ui.field_special_kibo = lambda: 'rare' if ui.index else None
    if bad == 'wild':
        ui.field_kibo_plates = lambda: [object()] if ui.index else []
    if bad == 'dialog':
        appear = ui.appear
        ui.appear = lambda a: (ui.index and a == mole.POPUP_CONFIRM) or appear(a)

    def frames(**kw):
        if not bad:
            # At 351.5° the ordinary 14° correction would turn away
            # between the first glimpse of the body and its gold glyph.
            for ui.index in range(2):
                clock.tick(.65)
                ui.score = 0
                ui.device.image = _east_exposure(ui.index, 'no_question')
                yield
                mole.walk_pulse.assert_not_called()
                ui.joystick.camera_turn.assert_not_called()
        for ui.index in range(1 if bad == 'single' else 2 if bad else 4):
            clock.tick(2.2 if bad == 'stale' else .65)
            ui.score = int(bad == 'score' and ui.index == 1)
            ui.device.image = _east_exposure(0 if bad == 'frozen' else ui.index % 2, bad)
            if bad == 'other_view' and not ui.index:
                ui.device.image = _exposure(0, None)
            yield

    ui.loop = frames
    assert mole._play(ui, spec, holes) in (FAILED, SKIP)
    if bad:
        mole.walk_pulse.assert_not_called()
    else:
        mole.walk_pulse.assert_called_once()
        assert mole.walk_pulse.call_args.args[2] == 1450
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _half_rings(tick, centres=((681, 403), (462, 390)), distances=(4.65, 5.81)):
    image = np.full((720, 1280, 3), (75, 64, 56), np.uint8)
    template = get_button(MG_MOLE_RING).templates[0].image
    for (x, y), distance in zip(centres, distances):
        scale = 11.66 / (distance + 4.)
        tile = cv2.resize(template, None, fx=scale, fy=scale)
        h, w = tile.shape[:2]
        u, v, cut = x - w // 2, y - h // 2, round(w * .46)
        image[v:v+h, u+cut:u+w] = tile[:, cut:]
    image[250:290, 510:560] = tick
    return image


@pytest.mark.parametrize('bad', [
    None, 'no_progress', 'lateral', 'offsign', 'wrong_hole', 'one', 'double', 'different_depth', 'different_spacing',
    'no_lip', 'wrong_heading', 'wrong_plane', 'wrong_sign', 'jp', 'holes', 'weak', 'wall', 'low_hp', 'lock',
])
def test_obscured_ring_requires_lip_and_separate_ground_reference(plaza, monkeypatch, bad):
    ui, spec, fix, holes = plaza
    start = (-214.20, -575.66)
    fix.position, fix.camera = (-214.22, -574.03), 350.4
    point = holes[3]
    image = ui.device.image = _half_rings(0)
    if bad == 'no_progress':
        start = (-214.20, -574.96)
    elif bad == 'lateral':
        start = (-216.1, -575.66)
    elif bad == 'offsign':
        start = (-214.20, -578.31)
    elif bad == 'wrong_hole':
        point = holes[4]
    elif bad == 'one':
        image[:, :550] = 60
    elif bad == 'double':
        image[354:386, 500:552] = image[375:407, 457:509]
    elif bad == 'different_depth':
        ui.device.image = _half_rings(0, ((681, 403), (462, 375)))
    elif bad == 'different_spacing':
        ui.device.image = _half_rings(0, ((681, 403), (484, 390)))
    elif bad == 'no_lip':
        image[385:424, 677:696] = 225
    elif bad == 'wrong_heading':
        fix.camera = 9.
    elif bad == 'wrong_plane':
        fix.plane = 101000
    elif bad == 'wrong_sign':
        ui._mole_sign_read = 12056
    elif bad == 'jp':
        monkeypatch.setattr(mole_rings, 'game_lang', lambda: 'jp')
    elif bad == 'holes':
        holes.pop()
    elif bad == 'weak':
        fix.similarity = .67
    elif bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    elif bad == 'low_hp':
        ui.hp_ratio = lambda: .97
    elif bad == 'lock':
        ui.is_field_locked_on = lambda: True
    pair = mole_rings.following_rings(ui, spec, fix, holes, start, point)
    if bad:
        assert pair is None
    else:
        assert pair.point == point and pair.other == holes[4]
        assert not pair.follows(pair)
        assert not mole._follow_ring(image, fix, holes, start, point, spec)
        assert mole._visible_hole(image, fix, holes, spec) is None
    ui.field_attack.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('case', ['12055', '20268', 'single', 'frozen', 'stale', 'plate', 'wet', 'wrong_score'])
def test_obscured_ring_only_advances_a_second_short_step(plaza, monkeypatch, case):
    ui, spec, fix, holes = plaza
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(mole, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    start, after, camera = (-214.20, -575.66), (-214.22, -574.03), (352.9, 350.4)
    if case == '20268':
        # A synthetic second scene using a different plane, sign, bearings and target index.
        spec = minigame_spec(20268)
        ui._mole_sign_read, fix.plane = spec.id, spec.plane
        ui.nav_walk = lambda _: load_walk(spec.plane)
        holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
        start, after, camera = (329.165, 311.225), (330.778, 311.576), (70.724, 70.724)
    if case == 'plate':
        ui.field_kibo_plates = lambda: [object()] if ui.index == 3 else []
    if case == 'wet':
        monkeypatch.setattr(mole, '_level_walk', lambda *a: ui.index < 2)

    def frames(**kw):
        for i in range(3 if case == 'single' else 4):
            ui.index = i
            ui.score = 1 if case == 'wrong_score' and i == 3 else 0
            clock.now += 2.5 if case == 'stale' and i == 3 else .65
            fix.position, fix.camera = (start, camera[0]) if i < 2 else (after, camera[1])
            if case == '20268':
                if i < 2:
                    image = _scene(60 * i, ())
                    image[365:391, 656:736] = get_button(MG_MOLE_RING).templates[0].image
                else:
                    image = _half_rings(60 * i, ((679, 409), (487, 360)), (3.922, 7.982))
            else:
                image = _scene(60 * i, ((707, 374),)) if i < 2 else _half_rings(0 if case == 'frozen' else 60 * i)
            ui.device.image = image
            yield None

    ui.loop = frames
    assert mole._play(ui, spec, holes) == (SKIP if case == 'plate' else FAILED)
    assert mole.walk_pulse.call_count == (2 if case in ('12055', '20268') else 1)
    assert all(0 < call.args[2] <= 1450 for call in mole.walk_pulse.call_args_list)
    ui.field_attack.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
