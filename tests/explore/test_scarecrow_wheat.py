"""Replay the 00:57:08 elite and the lower bars over bright wheat on PL20356."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import scarecrow as sc, scarecrow_wheat as wheat
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_minigame_scarecrow import _scene

EDGE = (1088, 168, 148)
CLIPPED = (1139, 173, 141)
LOW = (743, 405, 97)
NEAR = (793, 318, 143)


def _frame(pose, bad=None):
    a = np.full((720, 1280, 3), (218, 172, 109), np.uint8)
    x, y, w = pose
    a[y:y+4, x:x+w] = np.array([(250, 146, 132), (217, 88, 75), (193, 69, 58), (185, 71, 66)])[:, None]
    if bad == 'flat':
        a[y:y+4, x:x+w] = (193, 69, 58)
    if bad == 'flash':
        a[y, x:x+w] = (250, 212, 171)
    if bad == 'thin':
        a[y+2:y+4, x:x+w] = 100
    if bad == 'short':
        a[y:y+4, x+52:x+w] = 100
    a[y-29:y-5, x:x+55] = 84
    if bad != 'disc':
        a[y-21:y-7, x:x+15] = (235, 159, 72)
    if bad != 'glyph':
        a[y-17:y-11, x+4:x+10] = 225
    if bad != 'text':
        a[y-19:y-10, x+21:x+51:4] = 224
        a[y-19:y-10:3, x+22:x+51:4] = 206
    if bad == 'solid':
        a[y-29:y-5, x+18:x+55] = 254
    if x >= 1070:
        a[y+4:y+15, x:x+w] = 84
        if bad != 'white':
            a[y+11:y+13, x:x+w] = 215
        if bad == 'single':
            a[y+11, x:x+w] = 84
        if bad == 'misplaced':
            a[y+11:y+13, x:x+w] = 84
            a[y+5:y+7, x:x+w] = 215
    return a


@pytest.mark.parametrize('pose', [EDGE, CLIPPED, LOW, NEAR])
@pytest.mark.parametrize('bad', [None, 'disc', 'glyph', 'text', 'solid', 'thin', 'short', 'flat', 'flash'])
def test_fire_fill_disc_and_label_must_be_present_together(pose, bad):
    x, y, w = pose
    bar = wheat.wheat_bar(_frame(pose, bad))
    if bad:
        assert bar is None
    else:
        assert bar == EnemyBar(x, y, w, 3)


@pytest.mark.parametrize('bad', ['white', 'single', 'misplaced'])
def test_elite_behind_the_portrait_needs_its_own_second_gauge(bad):
    assert wheat.wheat_bar(_frame(EDGE, bad)) is None


def test_ambiguous_streaks_and_hud_regions_cannot_confirm_a_bar():
    a = _frame(EDGE)
    a[300:] = _frame(LOW)[300:]
    assert wheat.wheat_bar(a) is None
    assert wheat.wheat_bar(a[:400]) is None
    assert wheat.wheat_bar(_frame((950, 410, 98))) is None
    assert wheat.wheat_bar(_frame((730, 55, 96))) is None


@pytest.mark.parametrize('bad', [
    None, 'other', 'changed_layout', 'jp', 'before_contact', 'no_lock', 'no_combo', 'auto', 'stale',
    'frozen', 'only_one', 'different', 'weak', 'gap', 'hp', 'boss', 'bar_lost', 'combat_cut',
    'special', 'wild', 'close', 'popup', 'changed_frame',
])
def test_only_an_existing_guard_controller_can_use_a_fresh_pair(monkeypatch, bad):
    spec = minigame_spec(20395 if bad == 'other' else 20356)
    if bad == 'changed_layout':
        spec = replace(spec, int_param=spec.int_param + '|extra#1')
    ui = _scene(monkeypatch, spec, [])
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(anchor[0]+2., anchor[1]), similarity=.8 if bad == 'weak' else .96, inlier=.75,
        camera=61., local=True, plane=spec.plane)
    monkeypatch.setattr(sc, '_start', lambda *args: 'triggered')
    monkeypatch.setattr(sc, '_active', lambda _: True)
    monkeypatch.setattr(sc, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(sc, '_close_plate', lambda _: ui.i == 4 and bad == 'close')
    monkeypatch.setattr(sc, 'boss_hp_ratio', lambda _: .8 if bad == 'boss' and ui.i == 4 else None)
    original = EnemyBar(490, 223, 91, 4)
    monkeypatch.setattr(sc, '_wave_bars',
                        lambda _: [original] if ui.i in (1, 2) and bad != 'before_contact' else [])
    ui.field_special_kibo = lambda: 'rare' if bad == 'special' and ui.i == 4 else None
    ui.field_kibo_plates = lambda: [1] if bad == 'wild' and ui.i == 4 else []
    ui.hp_ratio = lambda: .1 if bad == 'hp' and ui.i == 4 else .94
    ui.is_combo = lambda: bad != 'no_combo'
    ui.is_auto_fighting = lambda: bad == 'auto' and ui.i == 4
    ui.is_field_locked_on = lambda: bad != 'no_lock'
    ui.is_in_main = lambda: bad != 'combat_cut' or ui.i != 4
    ui.appear = lambda a, **kw: a == sc.POPUP_CONFIRM and bad == 'popup' and ui.i == 4
    ui.control_step = Mock(return_value='attack')
    ui.i = -1

    def frames(**kw):
        for ui.i in range(4 if bad == 'only_one' else 5):
            ui.now += 1.6 if bad == 'gap' and ui.i == 4 else 1.
            if ui.i == 4 and bad == 'frozen':
                yield
                continue
            pose = LOW if bad == 'different' else CLIPPED
            ui.device.image = _frame(pose if ui.i == 4 else EDGE,
                                     'white' if bad == 'bar_lost' and ui.i == 4 else None)
            ui.device.image[200:280, 420:560] = 35*ui.i
            yield

    read = wheat.wheat_bar

    def measure(image):
        if bad == 'stale':
            ui.now += .8
        if bad == 'changed_frame':
            ui.device.image = image.copy()
        return read(image)

    monkeypatch.setattr(wheat, 'wheat_bar', measure)
    ui.loop = frames
    assert sc.defend_scarecrow(ui, spec) in (FAILED, SKIP)
    if bad == 'before_contact':
        ui.control_reset.assert_not_called()
        ui.control_step.assert_not_called()
    else:
        ui.control_reset.assert_called_once_with(keep_team=True, record_ocr=False)
        assert ui.control_step.call_count == (2 if bad is None else 1)
        if not bad:
            assert ui.control_step.call_args.args[0] == [EnemyBar(*CLIPPED, 3)]
        ui.control_end.assert_called_once()
    ui.field_fight.assert_not_called()
    assert not ui.actions
