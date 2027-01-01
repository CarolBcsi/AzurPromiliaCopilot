"""Replay PL10270's first approach at the neighbouring lit bowl."""

import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import fire_approach as approach
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_fire_altar import _altar, _row

ARRIVAL = (76.98, 282.45)
OVERSHOOT = (74.86, 279.11)
WRONG_BOWL = (78.25, 279.66)


def _entry(monkeypatch, start=ARRIVAL):
    spec = minigame_spec(10270)
    ui = _altar(spec, monkeypatch)
    ui.nav_walk = load_walk
    ui.nav_height_here = lambda _: 228.22
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.is_field_combat = ui.is_mounted = ui.is_flying = lambda: False
    ui.is_combo = ui.is_auto_fighting = lambda: False
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.position = start
    ui.frame = 0
    ui.fix = SimpleNamespace(plane=100000, local=True, camera=151.1, rotation=9., similarity=.954, inlier=.67)

    def update(*args, **kwargs):
        ui.fix.position = ui.minimap.position
        return ui.fix

    def loop(**kwargs):
        for _ in range(12):
            ui.frame += 1
            ui.device.image[120, 240] = ui.frame
            yield None

    ui.loop = loop
    ui.minimap.update = update
    monkeypatch.setattr(approach, 'walk_pulse', Mock())
    return ui, spec, ui.toggles[0]


def test_10270_dry_floor_but_neighbour_or_distance_excludes_all_three_stops(monkeypatch):
    ui, spec, goal = _entry(monkeypatch)
    others = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('sz') if o.idx != 1]
    walk = load_walk(spec.plane)
    for pos in (ARRIVAL, OVERSHOOT, WRONG_BOWL):
        assert approach._floor(walk.mesh, pos) == pytest.approx(228.22, abs=.02)
        assert approach._clear_approach(ui, spec, walk, pos, goal, others)
        distance = math.dist(pos, goal[:2])
        assert distance > 2.2 or any(math.dist(pos, other) < distance for other in others)
    assert not approach._clear_approach(ui, spec, walk, ARRIVAL, goal, [*others, (76.8, 281.3)])


def test_10270_short_steps_release_before_another_observation(monkeypatch):
    ui, spec, goal = _entry(monkeypatch)
    positions = iter([(76.9, 281.88), (76.75, 281.4)])

    def pulse(device, heading, duration):
        assert not ui.clicked and device is ui.device
        assert 95 <= duration <= 350
        ui.minimap.position = next(positions)
        ui.fix.rotation = 185.

    approach.walk_pulse.side_effect = pulse
    assert approach.approach_first_fire(ui, spec, ARRIVAL, goal, load_walk(spec.plane))
    first, second = approach.walk_pulse.call_args_list
    assert first.args[1:] == pytest.approx((40.9, 350), abs=.1)
    assert ui.frame == 6 and not ui.clicked


@pytest.mark.parametrize('bad', [
    'wall', 'water', 'steep', 'no_mesh', 'lower', 'gate', 'stalled', 'sliding', 'crossed', 'plane',
    'missing', 'turn', 'camera', 'single', 'frozen', 'combat', 'mounted', 'flying', 'protected', 'active', 'popup',
    'auto', 'combo', 'plate', 'enemy', 'restart',
])
def test_10270_short_approach_ends_on_lost_or_unsafe_evidence(monkeypatch, bad):
    ui, spec, goal = _entry(monkeypatch)
    walk = load_walk(spec.plane)
    if bad in ('wall', 'steep', 'water'):
        line = SimpleNamespace(is_blocked=bad == 'wall', steep=bad == 'steep', water=bad == 'water')
        walk = SimpleNamespace(mesh=walk.mesh, line=lambda *_: line)
    if bad == 'no_mesh':
        walk = SimpleNamespace(mesh=None)
    if bad == 'lower':
        ui.nav_height_here = lambda _: 220.
    if bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad in ('crossed', 'sliding'):
        def overshoot(*args):
            ui.minimap.position = OVERSHOOT if bad == 'crossed' else (77.6, 282.3)

        approach.walk_pulse.side_effect = overshoot
    if bad == 'plane':
        ui.fix.plane = 101000
    if bad == 'missing':
        ui.fix.local = False
    if bad == 'turn':
        def turns(**kwargs):
            yield None
            ui.device.image[120, 240] = 2
            ui.fix.camera += 20
            yield None

        ui.loop = turns
    if bad == 'camera':
        ui.fix.camera = None
    if bad in ('single', 'frozen'):
        ui.loop = lambda **kwargs: range(1 if bad == 'single' else 6)
    if bad in ('combat', 'mounted', 'flying'):
        setattr(ui, 'is_field_combat' if bad == 'combat' else f'is_{bad}', lambda: True)
    if bad == 'protected':
        ui.field_special_kibo = lambda: 'special'
    if bad == 'active':
        ui._mg_is_challenge_hud = lambda: True
    if bad == 'auto':
        ui.is_auto_fighting = lambda: True
    if bad == 'combo':
        ui.is_combo = lambda: True
    if bad == 'plate':
        monkeypatch.setattr(approach, '_close_plate', lambda _: True)
    if bad == 'enemy':
        monkeypatch.setattr(approach, 'enemy_bars', lambda _: [object()])
    if bad == 'restart':
        ui.appear = lambda a, **kwargs: a == approach.MG_SUBMAP_RESTART
    if bad == 'popup':
        ui.appear = lambda *args, **kwargs: True
    assert approach.approach_first_fire(ui, spec, ARRIVAL, goal, walk) is False
    assert approach.walk_pulse.call_count == int(bad in ('crossed', 'sliding', 'stalled'))
    assert not ui.clicked


def test_only_measured_cn_first_fire_uses_short_approach(monkeypatch):
    ui, spec, goal = _entry(monkeypatch)
    walk = load_walk(spec.plane)
    assert approach.approach_first_fire(ui, spec, ARRIVAL, goal, None) is None
    assert approach.approach_first_fire(ui, minigame_spec(20237), ARRIVAL, goal, walk) is None
    assert approach.approach_first_fire(ui, spec, spec.pos[:2], goal, walk) is None
    assert approach.approach_first_fire(ui, spec, (78.1, 283.8), ui.toggles[1], walk) is None
    approach.walk_pulse.assert_not_called()
    assert not ui.clicked


@pytest.mark.parametrize('rows', [[], ['调查并购买'], ['调查', '调查']])
def test_no_long_walk_or_click_after_unconfirmed_first_fire(monkeypatch, rows):
    ui, spec, _ = _entry(monkeypatch)

    def pulse(*args):
        ui.minimap.position = (76.75, 281.4)
        ui.fix.rotation = 185.

    approach.walk_pulse.side_effect = pulse
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [_row(word) for word in rows])
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    approach.walk_pulse.assert_called_once()
    assert not ui.moves and not ui.clicked and not ui.chest_count


@pytest.mark.parametrize('event', ['popup', 'combat'])
def test_10270_interrupt_between_prompt_reads_cancels_the_tap(monkeypatch, event):
    ui, spec, _ = _entry(monkeypatch)

    def pulse(*args):
        ui.minimap.position = (76.75, 281.4)
        ui.fix.rotation = 185.

    approach.walk_pulse.side_effect = pulse
    read = Mock(return_value=[_row('调查')])
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', read)
    if event == 'popup':
        ui.appear = lambda a, **kwargs: a == approach.POPUP_CONFIRM and read.called
    else:
        ui.is_field_combat = lambda: read.called
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    read.assert_called_once()
    assert not ui.moves and not ui.clicked


def test_10270_confirm_after_short_step_and_leave_second_bowl_to_original_route(monkeypatch):
    ui, spec, first = _entry(monkeypatch)
    prompt_frames = []

    def pulse(*args):
        assert not prompt_frames and not ui.clicked
        ui.minimap.position = (76.75, 281.4)
        ui.fix.rotation = 185.

    def read_row(image):
        prompt_frames.append((len(ui.clicked), ui.minimap.position))
        return [SimpleNamespace(ocr_text='调查', button='investigate', center=(842, 361))]

    approach.walk_pulse.side_effect = pulse
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', read_row)
    assert ui.solve_t09_spirit_steps(spec) == DONE
    approach.walk_pulse.assert_called_once()
    assert prompt_frames == [(0, (76.75, 281.4))] * 2 + [(1, ui.toggles[1][:2])] * 2
    assert ui.clicked == ['investigate', 'investigate']
    assert first not in ui.moves and ui.moves[-2:] == [ui.toggles[1], ui.chest]


def test_10270_goes_round_to_the_side_that_gives_the_row(monkeypatch):
    """JP 01-01 15:20: from (77.5, 281.1) no row, nor after the flank on the other side and back"""
    ui, spec, first = _entry(monkeypatch, (79.7, 281.89))
    moves = []

    def move(plane, pos, **kwargs):
        moves.append(pos[:2])
        known = ui.minimap.position[0] < 75.
        ui.minimap.position = pos[:2] if pos != first else (75.64, 280.37) if known else (77.53, 281.1)
        return True

    ui._mg_move_to = move
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: (
        [_row('調べる')] if ui.minimap.position != (77.53, 281.1) else []))
    ui.solve_t09_spirit_steps(spec)
    assert moves[:3] == [first[:2], (74.8, 279.9), first[:2]]
    assert ui.clicked


def test_10270_ends_the_walk_where_the_row_shows(monkeypatch):
    """JP 01-01 15:27:29: the row was there on the way in, and gone where the walk ended"""
    ui, spec, first = _entry(monkeypatch, (79.7, 281.89))
    walked = []

    def move(plane, pos, expected_end=(), **kwargs):
        for place in ((78.6, 281.5), (77.6, 281.1), (76.95, 281.15)) if pos == first else (pos[:2],):
            ui.minimap.position = place
            walked.append(place)
            if any(end() for end in expected_end):
                return False
        return True

    ui._mg_move_to = move
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: (
        [_row('調べる')] if ui.minimap.position != (76.95, 281.15) else []))
    ui.solve_t09_spirit_steps(spec)
    # Not at the first place, another bowl is as near there
    assert walked[:2] == [(78.6, 281.5), (77.6, 281.1)] and walked[2] != (76.95, 281.15) and ui.clicked
