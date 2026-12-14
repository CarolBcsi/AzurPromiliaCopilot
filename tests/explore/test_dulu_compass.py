"""Reproduce the rotating cone and the three distant discs on the five-animal meadow."""
from dataclasses import replace
from itertools import permutations
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.chest.indicator import ChestIndicator
from tasks.explore.minigames import dulu, escort
from tasks.explore.minigames import dulu_compass as compass
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController


def _view():
    fix = SimpleNamespace(plane=101000, position=(402.19, 1126.37), camera=113.4,
                          local=True, similarity=.98, inlier=.65)
    points = ((467, 265, 31), (584, 264, 23), (281, 274, 30), (633, 291, 9))
    return fix, [ChestIndicator((x, y), dist) for x, y, dist in points]


@pytest.mark.parametrize('order', list(permutations(range(4))))
def test_three_bearings_follow_the_meadow_even_when_the_cone_turns(order):
    fix, markers = _view()
    heading = compass.east_bearing([markers[i] for i in order], fix)
    assert heading == pytest.approx(150.07, abs=.15)
    assert dulu._herd_position(markers[3], fix.position, heading) == pytest.approx((407.35, 1119.), abs=.05)
    assert dulu._herd_position(markers[3], fix.position, fix.camera) == pytest.approx((410.73, 1123.54), abs=.05)


@pytest.mark.parametrize('bad', [
    'count', 'side', 'edge', 'overlap', 'ray', 'camera', 'no_near', 'range', 'off_site', 'plane', 'global',
    'similarity', 'inlier', 'jp', 'position', 'wrong_near',
])
def test_geometry_and_ranges_must_fit_the_same_three_animals(monkeypatch, bad):
    fix, markers = _view()
    if bad == 'count':
        markers.pop(1)
    if bad == 'side':
        markers[1].side = 'right'
    if bad == 'edge':
        markers[-1].point = (1060, 360)
    if bad == 'overlap':
        markers[-1].point = (565, 268)
    if bad == 'ray':
        markers[0].point = (420, 265)
    if bad == 'camera':
        fix.camera = 90.
    if bad == 'no_near':
        markers[3].distance = 22
    if bad == 'wrong_near':
        markers[3].distance = 2
    if bad == 'range':
        markers[1].distance = 27
    if bad == 'off_site':
        fix.position = (381., 1133.)
    if bad == 'plane':
        fix.plane = 100000
    if bad == 'global':
        fix.local = False
    if bad == 'similarity':
        fix.similarity = .7
    if bad == 'inlier':
        fix.inlier = .49
    if bad == 'jp':
        monkeypatch.setattr(compass, 'game_lang', lambda: 'jp')
    if bad == 'position':
        fix.position = None
    assert compass.east_bearing(markers, fix) is None


@pytest.mark.parametrize('case', [None, 'jp', 'hud', 'first', 'late', 'other', 'missing', 'changed', 'no_nav'])
def test_only_the_second_drive_at_the_original_pen_uses_three_references(monkeypatch, case):
    ui = Mock()
    ui._has_nav_context.return_value = case != 'no_nav'
    spawn = compass.NORTH if case != 'other' else (402., 1122., 241.)
    spec = minigame_spec(20004)
    monkeypatch.setattr(escort, '_herd_count', lambda ui, n: {'first': 0, 'late': 2, 'hud': None}.get(case, 1))
    if case == 'jp':
        monkeypatch.setattr(compass, 'game_lang', lambda: 'jp')
    if case == 'missing':
        monkeypatch.setattr(compass, 'minigame_spec', lambda _: None)
    if case == 'changed':
        monkeypatch.setattr(compass, 'minigame_spec', lambda _: replace(spec, objects=()))
    assert compass.meadow_reference(ui, spawn, compass.PEN) == (spec if not case else None)


@pytest.mark.parametrize('bad', [None, 'shift', 'plate', 'special', 'stale', 'no_heading', 'single', 'mixed'])
def test_reacquisition_requires_two_fresh_compatible_projections(monkeypatch, bad):
    ui = Mock()
    fix, markers = _view()
    ui.minimap.update.return_value = fix
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = True
    for fn in (ui.appear, ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_auto_fighting, ui.is_combo):
        fn.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    monkeypatch.setattr(dulu, 'escort_hud', lambda _: True)
    monkeypatch.setattr(dulu, '_markers', lambda *args, **kw: iter(markers))

    def loop(**kw):
        for i in range(1 if bad == 'single' else 2):
            ui.device.image[:] = 70 if bad == 'stale' else 70 + 60*i
            if i:
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = [1]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                if bad == 'shift':
                    markers[-1].point = (802, 295)
                if bad == 'mixed':
                    markers.pop(0)
                if bad == 'no_heading':
                    markers[1].distance = 29
            yield

    ui.loop.side_effect = loop
    point, turn = dulu._observe(ui, (406.77, 1126.9), rear_spec=minigame_spec(20004))
    if bad:
        assert point is None
    else:
        assert point == pytest.approx((407.35, 1119.), abs=.05)
        assert ui.map_camera == pytest.approx(150.07 + GotoController.CONE_OFFSET, abs=.15)
        assert turn is None
    ui.device.click.assert_not_called()
    ui.camera_set.assert_not_called()
