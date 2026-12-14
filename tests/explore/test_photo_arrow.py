"""PL10149 on the upper slab. Only two independently visible post-turn arrows can corroborate facing."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import photo_arrow as arrow
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult, MinimapTracker
from tasks.map.resource.resource import angle_diff
from tasks.map.route.walk import load_walk

HEIGHT = 215.02123575972638


@pytest.fixture(scope='module')
def tracker():
    result = MinimapTracker()
    result.map = SimpleNamespace(screen_to_bearing=lambda a: a)
    return result


def _scene(tracker, angle, tick, *, x=3, y=2):
    image = np.zeros((720, 1280, 3), np.uint8)
    image[180:270, 320:700] = tick
    # Uniform warm map under the already rotated player sprite.
    patch = image[99:128, 118:147]
    patch[:] = (187, 206, 149)
    rgb, mask = tracker.arrow_templates[angle]
    area = patch[y:y+25, x:x+25]
    area[mask != 0] = np.rint(rgb[mask != 0]).astype(np.uint8)
    return image


@pytest.mark.parametrize('angle', [0, 90, 192, 218, 300, 318, 323, 325, 326, 328, 330, 335, 346, 349])
def test_unbiased_full_circle_search_on_the_existing_player_sprite(tracker, angle):
    image = _scene(tracker, angle, 64)
    original = image.copy()
    result = arrow._arrow(tracker, image)
    assert abs(angle_diff(result, angle)) < .8
    assert np.array_equal(image, original)


@pytest.mark.parametrize('bad', ['blank', 'white', 'broad', 'yellow', 'mirrored', 'row', 'crop'])
def test_tent_or_ambiguous_marker_cannot_replace_the_arrow(tracker, bad):
    image = _scene(tracker, 325, 64)
    region = image[99:128, 118:147]
    region[:] = (173, 194, 145)
    if bad == 'white':
        region[10:20, 10:20] = 255
    if bad == 'broad':
        region[6:23, 8:22] = (233, 196, 60)
    if bad == 'yellow':
        region[10:16, 10:17] = (236, 199, 61)
    if bad == 'mirrored':
        region[7:11, 12:18] = (236, 199, 61)
        region[18:22, 12:18] = (236, 199, 61)
    if bad == 'row':
        region[12:14] = (238, 199, 60)
    if bad == 'crop':
        image = image[:-1]
    assert arrow._arrow(tracker, image) is None


def _fix(p, camera=326.1, rotation=None):
    return MinimapResult(100000, p, rotation, camera, .962, .679, True)


@pytest.fixture
def scene(tracker, monkeypatch):
    ui = Mock()
    mesh = load_walk(100000).mesh
    ui.nav_walk.return_value = load_walk(100000)
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_gate_at.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.appear.return_value = False
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.hp_ratio.return_value = 1.
    ui.minimap = tracker
    ui.device.image = _scene(tracker, 328, 46)
    previous = _fix((620.06, -257.29), 323.9, 349.)
    first = _fix((619.57, -257.32))
    second = _fix((619.54, -257.27), camera=327.7)
    ui.next_frames = [_scene(tracker, 327, 165)]
    monkeypatch.setattr(tracker, 'update', Mock(return_value=second))

    def frames(skip_first, timeout):
        assert skip_first is False
        for image in ui.next_frames:
            ui.device.image = image
            yield None

    ui.loop.side_effect = frames
    return ui, minigame_spec(10149), mesh, previous, first, second


@pytest.mark.parametrize('case', [
    None, 'duplicate_then_fresh', 'old', 'other', 'jp', 'prior_global', 'prior_no_heading',
    'prior_aligned', 'prior_unknown', 'outside', 'disagreement', 'wrong_arrow', 'other_side',
    'contradictory_normal_read', 'one', 'frozen', 'clock', 'weak', 'missing', 'global', 'camera',
    'wrong_plane', 'first_over', 'second_over', 'drift', 'height', 'gate', 'wall', 'water',
    'enemy', 'wild', 'special', 'close', 'popup', 'combat', 'mount', 'air', 'no_health', 'low',
])
def test_recheck_only_after_the_short_aligned_turn(monkeypatch, scene, case):
    ui, spec, mesh, previous, first, second = scene
    height = HEIGHT
    if case == 'duplicate_then_fresh':
        ui.next_frames.insert(0, ui.device.image.copy())
    if case == 'old':
        first.rotation = 346.
    if case == 'other':
        spec = minigame_spec(10148)
    if case == 'jp':
        monkeypatch.setattr(arrow, 'game_lang', lambda: 'jp')
    if case == 'prior_global':
        previous.local = False
    if case == 'prior_no_heading':
        previous.rotation = None
    if case == 'prior_aligned':
        previous.rotation = 326.
    if case == 'prior_unknown':
        previous.camera = None
    if case == 'outside':
        previous.position = (618., -257.3)
    if case in ('disagreement', 'wrong_arrow', 'other_side'):
        ui.next_frames = [_scene(ui.minimap, {'disagreement': 321, 'wrong_arrow': 346, 'other_side': 192}[case], 155)]
    if case == 'contradictory_normal_read':
        second.rotation = 345.
    if case == 'one':
        ui.next_frames = []
    if case in ('frozen', 'clock'):
        ui.next_frames = [ui.device.image.copy()]
        if case == 'clock':
            ui.next_frames[0][15:45, 600:740] = 247
    if case == 'weak':
        second.similarity = .8
    if case == 'missing':
        second.position = None
    if case == 'global':
        second.local = False
    if case == 'camera':
        second.camera = 333.
    if case == 'wrong_plane':
        first.plane = 101000
    if case == 'first_over':
        first.position = (619.55, -257.33)
    if case == 'second_over':
        second.position = (619.50, -257.27)
    if case == 'drift':
        second.position = (619.57, -257.18)
    if case == 'height':
        height = 214.4
    if case == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: 619.75 < p[0] < 619.94
    if case == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if case == 'water':
        ui.nav_walk.return_value = SimpleNamespace(mesh=mesh, line=lambda *_: SimpleNamespace(water=1))
    if case == 'enemy':
        monkeypatch.setattr(arrow, 'enemy_bars', lambda _: [1])
    if case == 'wild':
        ui.field_kibo_plates.return_value = [1]
    if case == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if case == 'close':
        monkeypatch.setattr(arrow, '_close_plate', lambda _: True)
    if case == 'popup':
        ui.appear.return_value = True
    if case == 'combat':
        ui.is_field_combat.return_value = True
    if case == 'mount':
        ui.is_mounted.return_value = True
    if case == 'air':
        ui.is_flying.return_value = True
    if case == 'no_health':
        ui.is_hp_bar.return_value = False
    if case == 'low':
        ui.hp_ratio.return_value = .42
    old = replace(second)
    result = arrow.confirm_facing(ui, spec, mesh, height, previous, first, 325.)
    if case in (None, 'duplicate_then_fresh'):
        assert result.position == second.position and result.rotation == pytest.approx(327., abs=1.)
        assert result is not second
    else:
        assert result is None
    assert old == second
    ui.device.click.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()
    ui.fly_takeoff.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'edge', 'height', 'water', 'unrelated'])
def test_entire_disk_must_have_one_continuous_dry_layer(bad):
    point = (0., 0.)
    vertices = np.array([[-2., -2.], [2., -2.], [2., 2.], [-2., 2.]])
    if bad == 'edge':
        point = (1.35, 0.)
    mesh = SimpleNamespace(vertices=vertices, triangles=[(0, 1, 2), (0, 2, 3)], tags=[0, 0],
                           candidates=lambda *a, **k: [0, 1], contains=lambda *_: True,
                           height=lambda t, p: HEIGHT + (2 * p[0] if bad == 'height' else 0))
    if bad == 'water':
        mesh.tags[1] = arrow.WATER_TAG
    if bad == 'unrelated':
        mesh.triangles[1] = (0, 1, 2)
    assert arrow._disk(mesh, point, HEIGHT) is (bad is None)
