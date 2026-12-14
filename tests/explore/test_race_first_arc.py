"""PL10053 first turn at 02:05:49. The narrow arc cannot prove a pickup."""
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import camps, race, race_ascent, race_flash
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.state import NavState
from tasks.map.minimap.minimap import MinimapResult
from tests.explore.test_race_flash import _image

PREVIOUS = (228.8, -416.62)
OVERLAP = (229.45, -413.41)


def _arc():
    a = np.zeros((720, 1280, 3), np.uint8)
    for row in range(27):
        x = 527-round(row*.19)
        a[578+row, x:x+3] = (120, 214, 178 if row >= 22 else 203)
    a[507:527, 946:970] = get_button(MG_RACE_SEED).templates[0].image
    return a


@pytest.mark.parametrize('bad', [
    None, 'orange', 'bar', 'upper', 'bolt', 'flat', 'missing', 'short', 'duplicate', 'distance', 'different',
])
def test_020549_verify_the_arc_and_the_separate_six_metre_marker(monkeypatch, bad):
    a = _arc()
    ui = MagicMock()
    ui.device.image = a
    ui.is_flying.return_value = True
    assert NavState.flight_stamina(ui) == 0.
    assert not race_flash._flash(a)
    if bad == 'orange':
        a[591:598, 517:521] = (230, 129, 42)
    if bad == 'bar':
        a[591:601, 539:588] = (76, 222, 131)
    if bad == 'upper':
        a[586:588, 521:527] = (115, 224, 161)
    if bad == 'bolt':
        a[596:603, 514:519] = (115, 224, 161)
    if bad == 'flat':
        a[578:605, 513:533] = 0
        a[578:605, 523:526] = (120, 214, 201)
        a[600:605, 523:526] = (120, 214, 172)
    if bad == 'short':
        a[578:584, 513:533] = 0
    if bad == 'missing':
        a[507:527, 946:970] = 0
    if bad in ('duplicate', 'different'):
        a[507:527, 810:834] = a[507:527, 946:970]
        if bad == 'different':
            a[507:527, 946:970] = 0
    monkeypatch.setattr(race_ascent.OCR_SEED_METRES, 'ocr_single_line', lambda _: '9m' if bad == 'distance' else '6m')
    assert (race_flash._narrow_arc(a) and race_flash._side_metres(a)) is (bad is None)


def _scene(clock, monkeypatch, bad):
    course = race.Course.from_spec(minigame_spec(10077 if bad == 'other' else 10053))
    ui = MagicMock()
    ui.nav_fly_has_stamina = {'glider': True, 'uncertain': None}.get(bad, False)
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui._has_nav_context.return_value = True
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_field_locked_on.return_value = ui.is_fly_up_locked.return_value = ui.is_combo.return_value = False
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.appear.return_value = False
    ui.is_mounted.return_value = ui.is_flying.return_value = True
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.hp_ratio.return_value = 1.
    ui.flight_stamina.side_effect = lambda: NavState.flight_stamina(ui)
    ui.p, ui.index = OVERLAP, 1
    ui.minimap.update.side_effect = lambda *a, **k: MinimapResult(
        plane=100000 if bad != 'plane' else 101000, position=ui.p, local=bad != 'global',
        camera=217.5 if bad != 'camera' else 145., similarity=.92, inlier=.65)
    ui.device.image = _arc()
    monkeypatch.setattr(race_ascent.OCR_SEED_METRES, 'ocr_single_line', lambda _: '6m')
    monkeypatch.setattr(race_flash, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'close')
    monkeypatch.setattr(race, '_active', lambda _: bad != 'missing')
    ui.score = 1 if bad == 'early' else 0
    monkeypatch.setattr(race, '_score', lambda *args: ui.score)

    def frames(skip_first, **kw):
        for i in ([1, 2, 3] if skip_first else [0, 1, 4]):
            if bad == 'single' and i == 3:
                break
            if skip_first and i == 1:
                yield
                continue
            clock.tick(1.3 if bad == 'slow' else .45)
            ui.index = i
            if i == 0:
                ui.p = PREVIOUS
            elif i == 1:
                ui.p = OVERLAP
            elif i == 2:
                if bad == 'low':
                    ui.flight_stamina.side_effect = lambda: .1
                if bad == 'positive':
                    ui.flight_stamina.side_effect = lambda: .8
                if bad == 'land':
                    ui.is_flying.return_value = False
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = [object()]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                if bad == 'locked':
                    ui.is_fly_up_locked.return_value = True
                if bad == 'combat':
                    ui.is_field_combat.return_value = True
                if bad == 'popup':
                    ui.appear.return_value = True
                if bad == 'changed':
                    ui.nav_fly_has_stamina = True
                if bad == 'lost':
                    ui.p = None
                if bad == 'far':
                    ui.p = course.seeds[1][:2]
                if bad == 'score':
                    ui.score = 1
                if bad == 'invalid':
                    ui.score = None
            a = _arc() if i == 1 or (i == 3 and bad == 'repeat_low') else np.zeros((720, 1280, 3), np.uint8)
            a[155:255, 360:470] = 68 if bad == 'frozen' else i*55
            if i == 3 and bad == 'bar':
                a[591:598, 554:585] = (74, 221, 130)
            if i == 3 and bad == 'orange':
                a[596, 550] = (228, 90, 43)
            ui.device.image = a
            yield

    ui.loop.side_effect = frames
    return ui, course


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'glider', 'uncertain', 'changed', 'low', 'repeat_low', 'positive', 'orange', 'bar',
    'early', 'score', 'invalid', 'plane', 'global', 'camera', 'missing', 'close', 'single', 'slow', 'expired',
    'plate', 'special', 'locked', 'combat', 'land', 'popup', 'lost', 'far', 'frozen', 'gate', 'wall', 'original',
])
def test_020549_require_two_clean_airborne_views_or_abort(monkeypatch, clock, bad):
    ui, course = _scene(clock, monkeypatch, bad)
    if bad == 'original':
        ui.device.image = _image()
    result = race_flash.review_first_arc(ui, course, Timer(50).start(), PREVIOUS, .2 if bad == 'expired' else 16.)
    if bad in ('jp', 'other', 'original'):
        assert result is None
    else:
        assert result is (bad is None)
    ui.device.click.assert_not_called()
    ui.joystick.steer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'repeat_low', 'bar', 'single', 'glider', 'uncertain', 'plate'])
def test_020549_no_horizontal_or_vertical_input_during_recheck(monkeypatch, clock, bad):
    ui, course = _scene(clock, monkeypatch, bad)
    stick = MagicMock()
    order = []
    stick.release.side_effect = lambda: order.append((ui.index, 'release'))
    stick.fly_vertical_release.side_effect = lambda: order.append((ui.index, 'vertical'))
    stick.steer.side_effect = lambda *a, **kw: order.append((ui.index, 'steer'))
    monkeypatch.setattr(race_flash, 'verify_first_orb', Mock(side_effect=AssertionError))
    assert not race._fly_race(ui, course, Timer(50).start(), stick, took_off=False)
    assert order[:3] == [(0, 'steer'), (1, 'release'), (1, 'vertical')]
    assert order[3:] == ([] if bad else [(4, 'steer')])
    stick.fly_up_hold.assert_not_called()
    stick.fly_down_hold.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
