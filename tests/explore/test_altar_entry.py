"""Approach the side where 开启 was visible without triggering the altar."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import altar, altar_entry as entry
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_altar import _ui


def _session(spec):
    ui = _ui(spec)
    ui.nav_walk = load_walk
    ui.nav_fly_has_stamina = False
    ui.appear = lambda *a, **k: False
    ui.nav_gate_at = lambda *a: False
    ui.collectible_flight_enabled = lambda *_: True
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui._nav_target_has_roof = lambda *a, **k: False
    return ui


@pytest.mark.parametrize('bad', [
    None, 'lang', 'other', 'stamina', 'locked', 'roof', 'door', 'mesh', 'pad', 'blocked',
])
def test_stair_landing_does_not_change_the_original_key(monkeypatch, bad):
    spec = minigame_spec(12062 if bad != 'other' else 10200)
    original = spec.to_route_target()
    ui = _session(spec)
    if bad == 'lang':
        monkeypatch.setattr(entry, 'game_lang', lambda: 'jp')
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'locked':
        ui.collectible_flight_enabled = lambda *_: False
    if bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    if bad == 'door':
        ui.nav_gate_at = lambda *a: True
    if bad == 'mesh':
        ui.nav_walk = lambda *_: None
    if bad == 'pad':
        monkeypatch.setattr(entry, '_clear_pad', lambda *args: False)
    if bad == 'blocked':
        ui.nav_flight_clear_of_gates = lambda *a: False
    result = entry.stair_target(ui, original)
    if bad:
        assert result is original
    else:
        assert result.key == original.key and result.ref == original.ref
        assert result.position == entry._STAIRS and result.height == pytest.approx(120.25, abs=.05)
    assert not ui.clicks


@pytest.mark.parametrize('pid,position', [(10200, (-529.79, -26.18)), (12062, entry._STAIRS)])
@pytest.mark.parametrize('bad', [
    None, 'active', 'unsafe', 'late', 'global', 'weak', 'other_plane', 'one', 'gate', 'stuck', 'drift', 'overrun',
])
def test_walk_only_from_the_safe_side_and_recheck_the_last_position(monkeypatch, pid, position, bad):
    spec = minigame_spec(pid)
    ui = _session(spec)
    ui.minimap.position = position
    pillar = spec.object_world_pos(spec.objects_by_tag('main')[0])
    target = entry._ENTRIES[pid][1]
    monkeypatch.setattr(altar, '_quiet_entrance', lambda _: bad != 'unsafe' and not (bad == 'late' and ui.moves))
    monkeypatch.setattr(altar, '_active', lambda _: bad == 'active')
    ui.loop = lambda **kwargs: range(1 if bad == 'one' else 2)

    def fix(*a, **k):
        p = ui.minimap.position
        if bad == 'drift' and not ui.moves:
            p = (position[0] + 1.25, position[1])
        if bad == 'overrun' and ui.moves:
            p = pillar[:2]
        return SimpleNamespace(position=p, plane=101000 if bad == 'other_plane' else 100000,
                               local=bad != 'global', similarity=.77 if bad == 'weak' else .94, inlier=.65)

    ui.minimap.update = fix
    if bad == 'gate':
        ui.nav_gate_at = lambda _, p: p == target
    if bad == 'stuck':
        ui._mg_move_to = Mock(return_value=False)
    assert entry.approach_main(ui, spec, pillar) is (None if bad == 'active' else bad is None)
    if bad in (None, 'late', 'overrun'):
        assert len(ui.moves) == 1 and ui.moves[0][:2] == target
    else:
        assert not ui.moves
    assert not ui.clicks


@pytest.mark.parametrize('count,sky,settled', [
    (4429, 1856, False), (4329, 1366, False), (339, 23, True), (171, 0, True),
    (59, 0, True), (0, 0, False), (360, 135, False),
])
def test_unchanged_minimap_alone_does_not_confirm_a_landing(count, sky, settled):
    a = np.zeros((56, 96), np.uint8)
    b = a.copy()
    b[:20].flat[:sky] = 62
    b[20:].flat[:count - sky] = 62
    assert entry._settled(a, b) is settled


def _stairs(monkeypatch, bad=None):
    spec = minigame_spec(12062)
    ui = _session(spec)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.position = (-462.89, 411.96)
    ui.joystick = SimpleNamespace(is_down=False)
    ui.is_world_dead = ui.is_field_locked_on = ui.is_fly_up_visible = lambda: False
    ui.is_hp_bar = lambda: True
    ui.nav_height_here = lambda _: 133. if bad == 'wrong_layer' else 120.25
    ui.steps, ui.frames = [], 0
    ui.hp_ratio = lambda: .91 if bad == 'hp' and ui.steps else 1.
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'global', plane=spec.plane,
        similarity=.96, inlier=.78, camera=315. if bad != 'no_camera' else None)
    monkeypatch.setattr(altar, '_quiet_entrance', lambda _: not (bad == 'late' and ui.steps))
    monkeypatch.setattr(altar, '_active', lambda _: bad == 'challenge' and bool(ui.steps))
    monkeypatch.setattr(entry, '_saddle_colour', lambda _: 'yellow' if bad == 'mounted' else 'white')

    def frames(skip_first, **kw):
        assert not skip_first
        for _ in range(10):
            ui.frames += 1
            image = ui.device.image
            if ui.frames <= 3 or bad == 'falling':
                image[108:552, 250:1020] = 78 if ui.frames % 2 else 148
            elif bad != 'frozen':
                image[310:403, 543:665] = 130 if ui.frames % 2 else 34
            yield None

    def step(device, direction, ms):
        assert device is ui.device and 0 < ms <= 555 and ui.frames >= 5
        ui.steps.append(ui.minimap.position)
        theta = math.radians(direction + 315. + GotoController.CONE_OFFSET)
        d = MotionModel.WALK_SPEED * ms / 1000.
        x, z = ui.minimap.position
        if bad == 'stuck':
            return
        if bad == 'slide':
            theta += math.pi / 2
        if bad == 'overrun':
            d += 2.
        ui.minimap.position = (x + d * math.sin(theta), z + d * math.cos(theta))

    ui.loop = frames
    monkeypatch.setattr(entry, 'walk_pulse', Mock(side_effect=step))
    return ui, spec


@pytest.mark.parametrize('start', [(-462.89, 411.96), (-462.98, 412.04), entry._STAIRS])
def test_12062_wait_out_the_drop_then_walk_only_to_the_old_verified_stance(monkeypatch, start):
    ui, spec = _stairs(monkeypatch)
    ui.minimap.position = start
    pillar, end = entry._ENTRIES[12062]
    assert math.dist(start, pillar[:2]) > 2.2
    assert entry.approach_main(ui, spec, pillar) is True
    assert 2 <= len(ui.steps) <= 6
    assert math.dist(ui.minimap.position, end) <= .45
    assert 1.3 <= math.dist(ui.minimap.position, pillar[:2]) <= 2.2
    for a, b in zip(ui.steps, [*ui.steps[1:], ui.minimap.position]):
        assert entry._lane(ui, spec.plane, ui.nav_walk(spec.plane), a, b, pillar) is not None
        assert math.dist(a, b) <= .721
    assert not ui.clicks and not ui.moves


@pytest.mark.parametrize('bad', [
    'frozen', 'falling', 'wrong_layer', 'global', 'no_camera', 'mounted', 'closed', 'unsafe',
    'stuck', 'hp', 'slide', 'overrun', 'late', 'challenge',
])
def test_12062_failed_measurement_never_repeats_a_step_or_activates(monkeypatch, bad):
    ui, spec = _stairs(monkeypatch, bad)
    pillar, end = entry._ENTRIES[12062]
    if bad == 'closed':
        ui.nav_gate_at = lambda _, p: p == end
    if bad == 'unsafe':
        ui.is_field_locked_on = lambda: True
    assert entry.approach_main(ui, spec, pillar) is False
    assert len(ui.steps) == int(bad in ('stuck', 'hp', 'slide', 'overrun', 'late', 'challenge'))
    assert not ui.clicks and not ui.moves


@pytest.mark.parametrize('rows, found', [
    ([('开启', (808, 364))], True), ([('开启', (808, 412))], False),
    ([('开启', (808, 364)), ('开启', (808, 412))], False), ([('调查', (808, 364))], False), ([], False),
])
def test_12062_start_row_on_the_stairs(monkeypatch, rows, found):
    """08:18:27 wave cl: 开启 stood in its slot after one measured step, 2.9 m short of the end point."""
    from types import SimpleNamespace

    from tasks.explore.minigames import altar_entry
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [
        SimpleNamespace(ocr_text=t, center=c, button=t) for t, c in rows])
    assert (altar_entry._start_row(None) is not None) is found
