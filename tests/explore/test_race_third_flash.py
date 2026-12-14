"""Reproduce the 01:46:38 marker overlap. A zero reading always releases both controls."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_third_flash as flash
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.state import NavState
from tasks.map.minimap.minimap import MinimapResult

STOP = (198.15, -263.47)


def _image():
    a = np.zeros((720, 1280, 3), np.uint8)
    a[536:540, 508:528] = (85, 200, 230)
    a[605:610, 551:576] = (85, 200, 230)
    a[579:592, 516:536] = (217, 240, 114)
    a[586:589, 521:525] = (114, 226, 127)
    return a


@pytest.mark.parametrize('bad', [None, 'orange', 'fill', 'lower', 'upper', 'icon', 'centre', 'deep'])
def test_014638_a_bare_empty_gauge_cannot_indicate_an_orb(bad):
    a = _image()
    ui = SimpleNamespace(device=SimpleNamespace(image=a), is_flying=lambda: True)
    assert NavState.flight_stamina(ui) == 0.
    if bad == 'orange':
        a[591:593, 529:531] = (233, 151, 83)
    if bad == 'fill':
        a[592:599, 534:538] = (68, 229, 115)
    if bad == 'lower':
        a[603:614, 549:576] = 0
    if bad == 'upper':
        a[530:551] = 0
    if bad == 'icon':
        a[586:589, 521:525] = 0
    if bad == 'centre':
        a[579:586, 516:536] = 0
    if bad == 'deep':
        a[595:599, 521:525] = (114, 226, 127)
    assert flash._orb(a) is (bad is None)


def _session(monkeypatch, clock, fault):
    ui = Mock()
    ui.nav_fly_has_stamina = {'glider': True, 'uncertain': None}.get(fault, False)
    ui.FLY_STAMINA_LAND_MIN = .2
    ui._has_nav_context.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_field_locked_on.return_value = ui.is_fly_up_locked.return_value = ui.nav_gate_at.return_value = False
    ui.appear.return_value = False
    ui.is_mounted.return_value = ui.is_flying.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.flight_stamina.side_effect = lambda: NavState.flight_stamina(ui)
    ui.minimap.update.side_effect = lambda *a, **k: MinimapResult(
        plane=ui.plane, position=ui.p, local=True, camera=164., similarity=.95, inlier=.74)
    ui.step = 6
    ui.p, ui.plane = STOP, 100000
    ui.device.image = _image()
    ui.count = 2
    course = race.Course.from_spec(minigame_spec(20116 if fault == 'other' else 10077))
    ui.stick = Mock()
    monkeypatch.setattr(flash, 'game_lang', lambda: 'jp' if fault == 'jp' else 'cn')
    monkeypatch.setattr(flash, '_range_marker', lambda _: (632, 600, 5 if fault == 'distance' else 6))
    monkeypatch.setattr(race, '_active', lambda _: not (fault == 'no_hud' and ui.step == 8))
    monkeypatch.setattr(race, '_score', lambda *_: ui.count)
    monkeypatch.setattr(flash, 'enemy_bars', lambda _: [1] if fault == 'enemy' and ui.step == 7 else [])
    monkeypatch.setattr(flash, '_close_plate', lambda _: fault == 'close' and ui.step == 7)

    def frames(skip_first, **kw):
        if not skip_first:
            for ui.step, dt in enumerate((.5, .5, .63, .46, .44, .5, .45)):
                clock.tick(dt)
                ui.device.image = _image() if ui.step == 6 else np.zeros((720, 1280, 3), np.uint8)
                ui.p = (course.seeds[0][:2], course.seeds[1][:2], (197.25, -258.57), STOP, STOP, STOP, STOP)[ui.step]
                ui.count = 1 if not ui.step else 2
                yield
            ui.step = 9
            clock.tick(.4)
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            yield
            return
        yield
        for ui.step in (7, 8):
            if ui.step == 8 and fault == 'one':
                break
            clock.tick(1.4 if fault == 'late' else .5)
            a = np.zeros((720, 1280, 3), np.uint8)
            a[200:320, 340:460] = 77 if fault == 'frozen' else (ui.step-6)*50
            if ui.step == 8:
                if fault == 'low':
                    a = _image()
                if fault == 'gauge':
                    a[591:599, 534:600] = (77, 227, 132)
                if fault == 'orange':
                    a[591:596, 539:548] = (235, 138, 50)
                if fault == 'lost':
                    ui.p = None
                if fault == 'plane':
                    ui.plane = 101000
                if fault == 'far':
                    ui.p = (193., -266.)
                if fault == 'dismount':
                    ui.is_mounted.return_value = ui.is_flying.return_value = False
                if fault == 'combat':
                    ui.is_field_combat.return_value = True
                if fault == 'locked':
                    ui.is_fly_up_locked.return_value = True
                if fault == 'popup':
                    ui.appear.return_value = True
                if fault == 'gate':
                    ui.nav_gate_at.return_value = True
                if fault == 'hp':
                    ui.hp_ratio.return_value = .3
                if fault == 'wild':
                    ui.field_kibo_plates.return_value = [object()]
                if fault == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                if fault == 'changed':
                    ui.nav_fly_has_stamina = True
                if fault == 'no_score':
                    ui.count = None
                if fault == 'drift':
                    ui.count = 3
            if fault == 'third':
                ui.p, ui.count = course.seeds[2][:2], 3
            ui.device.image = a
            yield

    ui.loop.side_effect = frames
    return ui, course


@pytest.mark.parametrize('bad', [
    None, 'third', 'jp', 'other', 'glider', 'uncertain', 'changed', 'gauge', 'orange', 'low', 'dismount',
    'one', 'frozen', 'late', 'locked', 'distance', 'far', 'lost', 'plane', 'combat', 'wild', 'special',
    'popup', 'no_hud', 'enemy', 'hp', 'gate', 'close', 'no_score', 'drift', 'expired', 'positive',
])
def test_only_two_new_gauge_free_flight_views_can_resume_observation(monkeypatch, clock, bad):
    ui, course = _session(monkeypatch, clock, bad)
    if bad == 'positive':
        ui.flight_stamina.side_effect = None
        ui.flight_stamina.return_value = .1
    timer = Timer(course.limit).start()
    assert flash.verify_retry(ui, course, timer, STOP, .2 if bad == 'expired' else 10.) is (bad in (None, 'third'))
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.joystick.steer.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'glider', 'uncertain', 'low', 'orange', 'dismount', 'frozen', 'wild'])
def test_014638_control_loop_releases_before_reading_without_granting_a_pickup(monkeypatch, clock, bad):
    ui, course = _session(monkeypatch, clock, bad)
    steer, release, vertical = [], [], []
    ui.stick.steer.side_effect = lambda *a, **k: steer.append(ui.step)
    ui.stick.release.side_effect = lambda: release.append(ui.step)
    ui.stick.fly_vertical_release.side_effect = lambda: vertical.append(ui.step)
    assert not race._fly_race(ui, course, Timer(course.limit).start(), ui.stick, took_off=False)
    assert 6 in release and 6 in vertical and not any(6 <= i <= 8 for i in steer)
    assert (9 in steer) is (bad is None)
    ui._mg_claim_all_rewards.assert_not_called()
    ui.device.click.assert_not_called()
