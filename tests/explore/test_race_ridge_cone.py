"""Verify the PL10117 heading and wait for the real PL12081 starting clock."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_ridge_cone as ridge
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult, MinimapTracker
from tasks.map.world.world import FAILED


def _session(monkeypatch):
    ui = Mock()
    ui.minimap = Mock(spec=MinimapTracker)
    ui.is_in_main.return_value = ui._mg_is_challenge_hud.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.appear.return_value = ui.is_fly_up_locked.return_value = False
    ui.flight_stamina.return_value = None
    ui.field_special_kibo.return_value = ui.nav_gate_at.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_fly_has_stamina = False
    ui.stamp, ui.inner, ui.arrow = 1., 313.97, 314.
    monkeypatch.setattr(ridge, 'time', SimpleNamespace(monotonic=lambda: ui.stamp))
    monkeypatch.setattr(ridge, '_cones', lambda *_: (ui.inner, None))
    monkeypatch.setattr(ridge, '_arrow', lambda *_: ui.arrow)
    course = race.Course.from_spec(minigame_spec(10117))
    fix = MinimapResult(plane=100000, position=(177.87, 286.09), local=True, camera=.8,
                        similarity=.90, inlier=.62)
    return ui, course, fix


def _image(n, x=653):
    frame = np.full((720, 1280, 3), 34, np.uint8)
    frame[120:214, 240:455] = 45 * n
    frame[405:425, x-12:x+12] = get_button(MG_RACE_SEED).templates[0].image
    return frame


@pytest.mark.parametrize('bad', [
    None, 'arrow', 'north', 'border', 'low', 'normal', 'moved', 'weak', 'missing', 'disagree', 'off_course',
    'old', 'elsewhere', 'unknown', 'no_marker', 'other_marker', 'map',
])
def test_10117_outer_north_requires_a_close_arrow_and_two_inner_rings(monkeypatch, bad):
    ui, course, fix = _session(monkeypatch)
    fix = replace(fix, similarity=.909, inlier={'low': .548, 'normal': .59}.get(bad, .573),
                  position=(177.87, 286.62) if bad == 'elsewhere' else (177.87, 286.13),
                  camera=10. if bad == 'north' else 359.6)
    tracker = ui.minimap
    tracker.result = replace(fix) if bad == 'old' else fix
    tracker.map = None if bad == 'map' else SimpleNamespace(screen_to_bearing=lambda v: v)
    tracker.get_minimap.return_value = np.zeros((128, 128, 3), np.uint8)
    tracker._locate.return_value = None if bad == 'missing' else SimpleNamespace(
        similarity=.909, inlier=.56 if bad == 'weak' else .573, border=bad == 'border',
        position=(177.87, 286.02) if bad == 'moved' else fix.position)
    tracker.update_camera.side_effect = [314.27, {'unknown': None, 'disagree': 312., 'off_course': 297.}.get(bad, 315.)]
    monkeypatch.setattr(ridge, '_arrow', lambda *args: 340. if bad == 'arrow' else 314.)
    marker = {'no_marker': None, 'other_marker': (660, 416)}.get(bad, (654, 416))
    assert ridge._northern_start(tracker, _image(1), fix, marker) == (None if bad else 314.27)
    assert tracker.result.camera == fix.camera
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'border', 'moved', 'weak', 'missing', 'disagree', 'off_course', 'old', 'elsewhere', 'unknown',
])
def test_10117_launch_annuli_must_agree_at_the_actual_start(monkeypatch, bad):
    ui, course, fix = _session(monkeypatch)
    fix = replace(fix, similarity=.907, inlier=.594)
    if bad == 'elsewhere':
        fix = replace(fix, position=(176., 287.))
    tracker = ui.minimap
    tracker.result = replace(fix) if bad == 'old' else fix
    tracker.map = SimpleNamespace(screen_to_bearing=lambda v: v)
    tracker.get_minimap.return_value = np.zeros((128, 128, 3), np.uint8)
    match = SimpleNamespace(similarity=.907, inlier=.574 if bad == 'weak' else .594, border=bad == 'border',
                            position=(178.02, 286.09) if bad == 'moved' else fix.position)
    tracker._locate.return_value = None if bad == 'missing' else match
    tracker.update_camera.side_effect = [314.83, {'unknown': None, 'disagree': 311., 'off_course': 60.}.get(bad, 315.5)]
    reading = ridge._launch_bands(tracker, _image(1), fix)
    assert reading == (None if bad else 314.83)
    assert tracker.result.camera == .8
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'gray', 'blank', 'two', 'not_white'])
def test_10117_dark_mount_needs_an_isolated_white_outline_and_blue_core(bad):
    image = _image(1)
    if bad == 'gray':
        image[:] = image.mean(axis=2, keepdims=True)
    if bad == 'blank':
        image[:] = 0
    if bad == 'two':
        image[360:380, 600:624] = image[405:425, 641:665]
    if bad == 'not_white':
        image = np.minimum(image, 221)
    assert ridge._rim(image) == (None if bad else (653, 415))


@pytest.mark.parametrize('bad', [
    None, 'old', 'global', 'weak', 'moved', 'other_plane', 'no_heading', 'wrong_arrow', 'inner', 'bad_cone',
    'one', 'missing', 'duplicate', 'side', 'combat', 'wild', 'special', 'stamina', 'flight', 'locked',
    'other', 'jp', 'changed', 'frozen', 'stale', 'gate', 'wall', 'normal',
])
def test_10117_correct_only_the_false_north_cone_on_the_measured_straight(monkeypatch, bad):
    ui, course, fix = _session(monkeypatch)
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(12061))
    if bad == 'jp':
        monkeypatch.setattr(ridge, 'game_lang', lambda: 'jp')
    if bad == 'changed':
        course = replace(course, seeds=course.seeds[::-1])
    launch = ridge.RidgeLaunch.for_course(course)
    if bad in ('other', 'jp', 'changed'):
        assert launch is None
        return
    if bad == 'old':
        fix = replace(fix, camera=358.2)
    if bad == 'normal':
        fix = replace(fix, camera=317.5)
        assert launch.camera(ui, fix) == 317.5
        return
    ui.device.image = _image(1)
    assert launch.camera(ui, fix) is None
    if bad == 'one':
        return
    ui.stamp += 1.65 if bad == 'stale' else .393
    ui.device.image = _image(1 if bad == 'frozen' else 2, 710 if bad == 'side' else 653)
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'weak':
        fix = replace(fix, inlier=.48)
    if bad == 'moved':
        fix = replace(fix, position=(178.26, 286.1))
    if bad == 'other_plane':
        fix = replace(fix, plane=101000)
    if bad == 'no_heading':
        ui.arrow = None
    if bad == 'wrong_arrow':
        ui.arrow = 302.
    if bad == 'inner':
        ui.inner = None
    if bad == 'bad_cone':
        ui.inner = 335.
    if bad == 'missing':
        ui.device.image[390:450] = 0
    if bad == 'duplicate':
        ui.device.image[450:470, 602:626] = get_button(MG_RACE_SEED).templates[0].image
    if bad == 'combat':
        ui.is_field_combat.return_value = True
    if bad == 'wild':
        ui.field_kibo_plates.return_value = [1]
    if bad == 'special':
        ui.field_special_kibo.return_value = 'special'
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'flight':
        ui.is_flying.return_value = False
    if bad == 'locked':
        ui.is_fly_up_locked.return_value = True
    if bad == 'gate':
        ui.nav_gate_at.return_value = object()
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    reading = launch.camera(ui, fix)
    if bad in (None, 'old'):
        assert reading == pytest.approx(313.97)
    elif bad == 'other_plane':
        assert reading == fix.camera
    else:
        assert reading is None
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_10117_cancel_a_westward_drift_then_keep_ordinary_measurements(monkeypatch):
    ui, course, fix = _session(monkeypatch)
    launch = ridge.RidgeLaunch.for_course(course)
    views = [(fix, 653), (fix, 653), (replace(fix, position=(176.48, 286.65), camera=359.6), 664),
             (replace(fix, position=(173.73, 286.61), camera=2.8), 696)]
    for i, (current, centre) in enumerate(views, 1):
        ui.device.image = _image(i, centre)
        ui.stamp += .5
        heading = launch.camera(ui, current)
        if i in (2, 3):
            assert heading == pytest.approx(313.97)
        else:
            assert heading is None
    assert launch.camera(ui, replace(fix, camera=319.9)) == 319.9


def test_10117_original_deadline_after_the_countdown_still_checks_the_heading(monkeypatch, clock):
    ui, course, fix = _session(monkeypatch)
    timer = Timer(course.limit).start()
    clock.tick(5.32)
    stick = Mock()
    raw = []

    def frames(**kw):
        for i in range(1, 5):
            clock.tick(.55)
            ui.stamp += .55
            ui.device.image = _image(i)
            ui.minimap.update.return_value = fix
            yield

    def steer(heading, **kw):
        raw.append((heading - stick.camera + 180.) % 360. - 180.)

    ui.loop.side_effect = frames
    stick.steer.side_effect = steer
    assert not race._fly_race(ui, course, timer, stick, took_off=False)
    assert timer.current_time() > 7.
    assert len(raw) == 3 and all(abs(x) < 3. for x in raw)
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'frozen', 'reversed', 'old', 'moved', 'late', 'popup', 'read', 'global', 'ground', 'locked', 'jp',
])
def test_12081_does_not_hold_the_stick_during_the_automatic_launch(monkeypatch, bad):
    ui, _, _ = _session(monkeypatch)
    spec = minigame_spec(12081)
    ui.is_flying.return_value = bad != 'ground'
    ui.is_fly_up_locked.return_value = bad == 'locked'
    ui.appear.return_value = bad == 'popup'
    texts = ['', '2', 'R', '', '01:39', '01:39', '01:39', '01:38']
    if bad == 'frozen':
        texts[-1] = '01:39'
    if bad == 'reversed':
        texts[-1] = '01:40'
    if bad == 'late':
        texts[-1] = '01:31'
    if bad == 'old':
        texts = ['01:40', '01:39']

    def frames(**kw):
        for i in range(len(texts)):
            ui.index = i
            ui.device.image = i
            x = 296.5 if bad == 'moved' and i == len(texts)-1 else 294.82
            ui.minimap.update.return_value = MinimapResult(position=(x, -620.24), plane=100000, camera=9.,
                                                          local=bad != 'global', similarity=.97, inlier=.65)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_start', lambda *args: True)
    monkeypatch.setattr(race, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(race.OCR_RACE_CLOCK, 'ocr_single_line', lambda i: texts[i])
    monkeypatch.setattr(race, '_score', lambda *_: 3 if bad == 'read' else 0)
    monkeypatch.setattr(race, '_race', Mock(return_value=False))
    assert race.mount_race(ui, spec) == FAILED
    bypass = bad in ('ground', 'locked', 'jp')
    assert ui.loop.call_count == int(not bypass)
    assert race._race.call_count == int(bypass or bad in (None, 'old'))
    if bad in (None, 'old'):
        assert ui.index == len(texts)-1
        assert race._race.call_args.args[2].limit == 100
    ui.joystick.steer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
