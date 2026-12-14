"""Cave descent at 15/19. Require twin markers and two stationary, independently moving crowns."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_descent as descent
from tasks.explore.minigames.chick_course import FAR, STACK
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_chick import _transformed


def _frame(offset):
    a = np.zeros((720, 1280, 3), np.uint8)
    a[411:585, 312:987] = (120, 179, 52)
    a[432+offset:472+offset, 387:932] = (152, 211, 78)
    return a


def _client(monkeypatch):
    ui = _transformed()
    ui._mg_chick_course = 10105
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = ui.joystick.is_down = False
    ui.nav_flight_clear_of_gates.return_value = ui._has_nav_context.return_value = True
    ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.fix = MinimapResult(plane=100000, position=(171.52, -458.57), camera=227.,
                           local=True, similarity=.96, inlier=.69)
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    ui.hits = [SimpleNamespace(area=area) for area in [(450, 567, 474, 587), (634, 590, 658, 610)]]
    monkeypatch.setattr(descent, 'get_button', lambda _: SimpleNamespace(match_multi=lambda *a, **kw: ui.hits))
    monkeypatch.setattr(descent.OCR_SEED_METRES, 'ocr_single_line', Mock(return_value='10m'))
    monkeypatch.setattr(descent, 'enemy_bars', lambda _: [])
    return ui, minigame_spec(10105)


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'motion', 'camera', 'missing', 'global', 'weak', 'floor', 'label', 'extra', 'single',
    'misaligned', 'jp', 'different', 'stale', 'gate', 'plate', 'rare', 'combo', 'covered', 'health_bar', 'shift',
])
def test_last_column_observation(monkeypatch, bad):
    ui, spec = _client(monkeypatch)
    before = _frame(0)
    image = ui.device.image = _frame(0 if bad == 'duplicate' else 24)
    fix = ui.fix
    if bad == 'motion':
        fix = replace(fix, position=(171.11, -458.54))
    if bad == 'camera':
        fix = replace(fix, camera=219.)
    if bad == 'missing':
        fix = replace(fix, camera=None)
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'weak':
        fix = replace(fix, similarity=.84)
    if bad == 'floor':
        image[390:550] = 0
    if bad == 'covered':
        before[250:320] = (120, 179, 52)
    if bad == 'label':
        descent.OCR_SEED_METRES.ocr_single_line.side_effect = ['10m', '1m']
    if bad == 'extra':
        ui.hits.append(ui.hits[-1])
    if bad == 'single':
        ui.hits.pop()
    if bad == 'misaligned':
        ui.hits[1].area = (700, 590, 724, 610)
    if bad == 'jp':
        monkeypatch.setattr(descent, 'game_lang', lambda: 'jp')
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'plate':
        ui.field_kibo_plates.return_value = [object()]
    if bad == 'rare':
        ui.field_special_kibo.return_value = ('special',)
    if bad == 'combo':
        ui.is_combo.return_value = True
    if bad == 'health_bar':
        monkeypatch.setattr(descent, 'enemy_bars', lambda _: [object()])
    if bad == 'shift':
        ui.device.image = image.copy()
    monkeypatch.setattr(descent, 'time', SimpleNamespace(perf_counter=lambda: 3. if bad == 'stale' else 1.6))
    history = [(fix, before, 1.), (ui.fix, image, 1.4)]
    remaining = FAR[1:] if bad == 'different' else FAR
    assert descent.over_stack(ui, spec, FAR[1], remaining, STACK[-1][2], history) is (bad is None)
    ui.device.click.assert_not_called()
    ui.nav_height_set.assert_not_called()


@pytest.mark.parametrize('case', ['three', 'one', 'late', 'unchanged', 'overcount', 'lost'])
def test_fold_once_and_wait_for_full_seed_reads(monkeypatch, clock, case):
    ui, spec = _client(monkeypatch)
    position = ui.fix.position
    ui.fix = replace(ui.fix, position=(170.90, -459.36))
    value = 16 if case == 'one' else 19 if case == 'overcount' else 18
    ui.reads = 0

    def frames(**kw):
        for i in range(13):
            clock.tick(.45)
            ui.device.image = _frame(24 * (i % 2))
            yield

    def score(*args):
        if ui.device.click.called:
            ui.reads += 1
            if case == 'lost':
                return value if ui.reads == 1 else None
            if case == 'unchanged' or case == 'late' and ui.reads < 3:
                return 15
            return value
        return 15

    def step(*args):
        ui.fix = replace(ui.fix, position=position)

    ui.loop.side_effect = frames
    monkeypatch.setattr(chick, 'walk_pulse', step)
    monkeypatch.setattr(chick, '_score', score)
    result = chick._pick_up(ui, spec, FAR[1], 19, 15, STACK[-1][2], chick.Timer(150).start(), remaining=FAR)
    ui.device.click.assert_called_once_with(chick.CHICK_FLIGHT)
    if case == 'overcount':
        # _collect validates a reported increase against the actual number in this column.
        assert result is None or result - 15 > len(FAR[1:])
    else:
        assert result == (None if case in ('lost', 'unchanged') else value)
    assert ui.reads >= 2
    ui._mg_claim_all_rewards.assert_not_called()
