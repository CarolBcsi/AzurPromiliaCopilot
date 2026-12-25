"""Reproduce the two-marker views of the second Dulu in PL12054 and PL20115."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import dulu, escort
from tasks.explore.minigames.data import minigame_spec


def _scene(monkeypatch, pl, here, cameras, frames):
    spec = minigame_spec(pl)
    animals = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    pen = spec.object_world_pos(spec.objects_by_tag('trigger')[0])
    props = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
    reference = escort._herd_order(animals, pen, props)[2]
    ui = Mock()
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button: button == dulu.MG_SUBMAP_CHALLENGE_CHECK
    ui.match_white.return_value = False
    ui.map_camera = None
    samples = [SimpleNamespace(position=here, camera=c, similarity=.97, inlier=.8, local=True)
               for c in cameras]
    ui.minimap.update.side_effect = iter(samples)
    ui.minimap.position = here
    ui.loop.side_effect = lambda **kw: range(len(samples))
    markers = Mock(side_effect=frames)
    monkeypatch.setattr(dulu, '_markers', markers)
    return ui, reference, samples, markers


def _markers(a, b):
    return [dulu.ChestIndicator((x, y), dist) for x, y, dist in (a, b)]


def test_12054_recover_the_same_animal_after_camera_turn_with_no_readable_cone(monkeypatch):
    # 20:32:32 and 20:32:43. Both markers moved left on screen.
    # The player stood still and the nearer range stayed at 8m.
    before = _markers((836, 295, 36), (906, 386, 8))
    after = _markers((466, 294, 36), (613, 371, 8))
    expected = (-3.084, -481.967)
    ui, ref, _, _ = _scene(monkeypatch, 12054, (-7.45, -476.81), [134.4, 134.6], [before, before])
    old, turn = dulu._observe(ui, expected, ref)
    assert turn is None and old == pytest.approx((-6.47, -484.75), abs=.02)
    ui, ref, _, _ = _scene(monkeypatch, 12054, (-7.44, -476.81), [None, None], [after, after])
    new, turn = dulu._observe(ui, old, ref)
    assert turn is None and new == pytest.approx((-5.85, -484.65), abs=.02)
    assert math.dist(new, old) < .7
    assert ui.map_camera == pytest.approx(173.8, abs=.1)
    ui.camera_set.assert_not_called()
    ui.device.touch_send.assert_not_called()


def test_20115_distant_range_confirms_bearing_across_a_40_degree_cone_error(monkeypatch):
    pair = _markers((494, 257, 56), (764, 269, 9))
    ui, ref, _, _ = _scene(monkeypatch, 20115, (753.06, -113.18), [323.1, 283.1], [pair, pair[::-1]])
    point, turn = dulu._observe(ui, (750.256, -112.73), ref)
    assert turn is None and point == pytest.approx((745.37, -108.50), abs=.03)
    assert math.dist(point, ui.minimap.position) == pytest.approx(9.)
    assert ui.map_camera == pytest.approx(283.9, abs=.1)
    ui.camera_set.assert_not_called()
    ui.device.touch_send.assert_not_called()


@pytest.mark.parametrize('bad', [
    'near_only', 'far_only', 'one_pair', 'wrong_spawn', 'ambiguous', 'two_far', 'two_near', 'label',
    'arrow', 'edge', 'overlap', 'distance', 'far_shift', 'near_shift', 'map_shift', 'lost', 'global',
    'weak', 'hud', 'popup', 'jp', 'no_reference', 'off_course',
])
def test_reference_does_not_authorise_a_walk_from_one_or_unstable_marker(monkeypatch, bad):
    pair = _markers((494, 257, 56), (764, 269, 9))
    far, near = pair
    alternate = {
        'near_only': [near], 'far_only': [far], 'one_pair': [near], 'ambiguous': [far, near, near],
        'two_far': [far, far], 'two_near': [near, near],
        'label': [dulu.ChestIndicator(far.point, 0), near],
        'arrow': [dulu.ChestIndicator(far.point, 56, 'left'), near],
        'edge': [dulu.ChestIndicator((227, 270), 56), near],
        'overlap': [far, dulu.ChestIndicator((515, 262), 9)],
        'distance': [dulu.ChestIndicator(far.point, 61), near],
        'far_shift': [dulu.ChestIndicator((620, 257), 56), near],
        'near_shift': [far, dulu.ChestIndicator((656, 269), 9)],
    }.get(bad, pair)
    first = alternate if bad in ('far_only', 'near_only') else pair
    ui, ref, fixes, _ = _scene(monkeypatch, 20115, (753.06, -113.18),
                               [None, 283.1 if bad == 'one_pair' else None], [first, alternate])
    expected = (750.256, -112.73)
    if bad == 'wrong_spawn':
        ref = (728.884, -78.418, 237.42)
    if bad == 'no_reference':
        ref = None
    if bad == 'off_course':
        expected = (754.30, -111.54)
    if bad == 'map_shift':
        fixes[1].position = (753.07, -112.18)
    if bad == 'lost':
        fixes[1].position = None
    if bad == 'global':
        fixes[1].local = False
    if bad == 'weak':
        fixes[1].inlier = .1
    if bad == 'hud':
        ui.appear.side_effect = lambda button: False
    if bad == 'popup':
        ui.appear.side_effect = lambda button: True
    if bad == 'jp':
        monkeypatch.setattr(dulu, 'game_lang', lambda: 'jp')
    assert dulu._observe(ui, expected, ref) == (None, None)
    ui.camera_set.assert_not_called()
    ui.device.touch_send.assert_not_called()


def test_distant_marker_is_never_a_destination_or_added_without_a_request(monkeypatch):
    here = (753.06, -113.18)
    monkeypatch.setattr(dulu, 'marker_centres', lambda _: [(494, 257), (764, 269)])
    monkeypatch.setattr(dulu, '_drawn', lambda *_: None)
    monkeypatch.setattr(dulu, 'arrow_side', lambda *args: '')
    distances = iter([56, 9, 56, 9])
    monkeypatch.setattr(dulu.Digit, 'ocr_single_line', lambda *a: next(distances))
    only, = list(dulu._markers(None))
    far, near = list(dulu._markers(None, include_distant=True))
    assert far.distance == 56 and near == only and near.distance == 9
    assert dulu._herd_position(far, here, 286.9) is None
    assert dulu._track([far], here, 286.9, (696.8, -115.21)) == (None, None)
