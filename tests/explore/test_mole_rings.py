"""Two independently measured empty rings may authorize only the first PL12055 approach."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.mole.asset import MG_MOLE_SHADED_RING
from module.base.button import get_button
from tasks.explore.minigames import mole, mole_rings
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED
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
