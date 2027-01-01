"""Use only masked minimap icons from a verified transition and a second terrain."""
from dataclasses import replace
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
from module.base.button import get_button
from tasks.explore.minigames import marker
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult


def _image(checked=True, centre=(129, 91), version=0):
    frame = np.full((720, 1280, 3), (82, 124, 98), np.uint8)
    x, y = centre
    asset = MG_MARKER_COMPLETE if checked else MG_MARKER_PENDING
    frame[y - 10:y + 11, x - 8:x + 9] = get_button(asset).templates[version].image
    return frame


def _fix(position=(128.4, 575.8), plane=100000):
    return MinimapResult(plane=plane, position=position, similarity=.902, inlier=.73, local=True)


def test_10179_tent_remains_but_the_tick_changes_at_the_verified_chest_open():
    spec = minigame_spec(10179)
    reader = marker.MarkerConfirmation(spec)
    # 06:50:05.358 — the same tent at (129,91) in four consecutive frames.
    assert reader.observe(_image(False), _fix()) is None
    assert reader.observe(_image(False), _fix()) is False
    assert reader.observe(_image(), _fix((128.5, 575.8))) is None
    assert reader.observe(_image(), _fix((128.5, 575.8))) is True


@pytest.mark.parametrize('pl, position, centre', [
    (20066, (352.58, 938.13), (138, 94)), (20314, (53.16, 1140.46), (151, 123)),
])
def test_101000_projected_tent_never_uses_an_adjacent_completed_challenge(pl, position, centre):
    spec = minigame_spec(pl)
    fix = _fix(position, 101000)
    image = _image(True, centre, 1)
    assert marker.completed_marker(image, fix, spec) is True
    neighbour = _image(True, (143, 104), 1)
    assert marker.completed_marker(neighbour, fix, spec) is None
    # No HUD check can turn a regional star icon into a gold chest claim.
    assert marker.completed_marker(image, fix, replace(spec, scores=(1, 2, 3))) is None


@pytest.mark.parametrize('bad', [
    {'local': False}, {'position': None}, {'plane': 101000}, {'similarity': .67}, {'inlier': .41},
    {'position': (125.89, 591.42)}, {'position': (125.89, 532.)}, {'position': (128.4, float('nan'))},
])
def test_missing_wrong_plane_or_occluded_fix_resets_confirmation(bad):
    reader = marker.MarkerConfirmation(minigame_spec(10179))
    assert reader.observe(_image(), _fix()) is None
    assert reader.observe(_image(), replace(_fix(), **bad)) is None
    assert reader.observe(_image(), _fix()) is None


def test_20314_fris_lookout_requires_its_own_green_tick_over_the_road():
    reader = marker.MarkerConfirmation(minigame_spec(20314))
    fix = _fix((52.48, 1140.51), 101000)
    adjacent = _image(True, (143, 104), 2)
    assert reader.observe(adjacent, fix) is None
    expected = _image(True, (151, 123), 2)
    assert reader.observe(expected, fix) is None
    assert reader.observe(expected, fix) is True
    unchecked = _image(False, (151, 123))
    assert reader.observe(unchecked, fix) is None
    assert reader.observe(unchecked, fix) is False


def test_two_fresh_matches_after_a_move_are_required():
    reader = marker.MarkerConfirmation(minigame_spec(10179))
    assert reader.observe(_image(), _fix()) is None
    assert reader.observe(_image(), _fix((128.95, 575.8))) is None
    assert reader.observe(_image(), _fix((128.96, 575.8))) is True


@pytest.mark.parametrize('issue', ['fog', 'blank', 'tick_only', 'grayscale', 'covered', 'green_patch', 'bad_shape'])
def test_absent_or_damaged_tent_never_establishes_a_verdict(issue):
    image = _image()
    face = image[81:102, 121:138]
    if issue == 'fog':
        face[:10] = 0
    elif issue == 'blank':
        face[:] = 115
    elif issue == 'tick_only':
        face[:12] = 115
    elif issue == 'grayscale':
        face[:] = face.mean(axis=2, keepdims=True)
    elif issue == 'covered':
        face[12:, 9:] = (233, 178, 59)
    elif issue == 'green_patch':
        face[12:, 9:] = (80, 177, 115)
    elif issue == 'bad_shape':
        image = image[:180]
    assert marker.completed_marker(image, _fix(), minigame_spec(10179)) is None


def _on(ground, checked, version=0):
    """The tent on another ground: only its white pixels and, with a tick, the disc are kept"""
    image = _image(checked, version=version)
    face = image[81:102, 121:138].copy()
    keep = face.min(axis=2) > 150
    if checked:
        keep[12:, 9:] = True
    image[:] = ground
    tent = image[81:102, 121:138]
    tent[keep] = face[keep]
    return image


@pytest.mark.parametrize('lang', ['cn', 'jp'])
@pytest.mark.parametrize('ground', [
    (66, 128, 122), (200, 160, 80), (117, 85, 28), (30, 70, 60), (90, 110, 170), (125, 120, 118),
])
def test_the_ground_does_not_matter(monkeypatch, ground, lang):
    # 12036 stands on teal, 20113 on brown ground, and no look gave anything there. The tents of the Japanese client
    # are the same ones
    monkeypatch.setattr('module.base.lang.game_lang', lambda: lang)
    for version in range(3):
        assert marker.completed_marker(_on(ground, True, version), _fix(), minigame_spec(10179)) is True
    assert marker.completed_marker(_on(ground, False), _fix(), minigame_spec(10179)) is False


@pytest.mark.parametrize('checked', [True, False])
@pytest.mark.parametrize('ground', [(66, 128, 122), (200, 160, 80), (117, 85, 28)])
def test_another_tent_beside_it_is_seen_on_any_ground(ground, checked):
    from tasks.explore.minigames.purification_entry import _other_tent

    image, spec = _on(ground, checked), minigame_spec(10179)
    assert not _other_tent(image, _fix(), spec)
    image[90:111, 141:158] = image[81:102, 121:138].copy()
    assert _other_tent(image, _fix(), spec)


@pytest.mark.parametrize('checked', [True, False])
def test_the_arrow_of_a_tent_on_another_height_covers_no_tick(checked):
    image = _image(checked)
    # Above in place of the flag, below in place of the lower edge
    image[81:86, 121:138] = (82, 124, 98)
    image[79:84, 126:133] = (240, 240, 230)
    image[98:102, 121:130] = (82, 124, 98)
    assert marker.completed_marker(image, _fix(), minigame_spec(10179)) is checked


def test_a_tent_behind_another_one_shows_no_open_leg():
    # 10194 stands 9.7 pixels west of 10113, whose tent may cover its right leg
    spec = minigame_spec(10194)
    assert marker._neighbours(spec) == (True, False)
    assert marker._neighbours(minigame_spec(10113)) == (False, False)
    crop = _image(False)[79:104, 119:140]
    assert marker._classify(crop) is False and marker._classify(crop, hidden=True) is None
    assert marker._classify(_image()[79:104, 119:140], hidden=True) is True
    # The tents of challenges that are not in the catalogue count too, the two rows at (400, 300, 200) do not
    assert marker._neighbours(minigame_spec(10186)) == marker._neighbours(minigame_spec(20114)) == (True, False)
    assert marker._neighbours(minigame_spec(10117))[1] and marker._neighbours(minigame_spec(20203)) == (False, False)
    # Two challenges at the same place: nobody knows whose tick it is
    assert marker._neighbours(minigame_spec(20102))[1] and marker._neighbours(minigame_spec(20133))[1]
    # Nothing to walk for, a ui without any method does
    for pl in 10117, 20100, 20102, 20132, 20133:
        assert marker.log_marker_tick(SimpleNamespace(), minigame_spec(pl), 'after') is None


def test_her_own_arrow_over_the_leg_gives_nothing():
    for checked in True, False:
        image = _image(checked)
        cv2.fillConvexPoly(image, np.array([(128, 91), (146, 98), (131, 106)]), (250, 200, 90))
        assert marker.completed_marker(image, _fix(), minigame_spec(10179)) is None


def _record():
    from tasks.map.route.record import RouteRecord

    return RouteRecord(SimpleNamespace(load=dict, save=lambda data: None))


def _stop(playable_id):
    return SimpleNamespace(target=minigame_spec(playable_id).to_route_target(), kind='minigame')


def _past(metres, checked=True):
    """The tent of 10179 from so many metres further on"""
    from tasks.map.resource.resource import load_map

    world, (x, z) = load_map(100000).world_to_image, _fix().position
    (u, v), (pu, pv) = world(x, z), world(x + metres, z)
    return _image(checked, (round(129 + u - pu), round(91 + v - pv))), _fix((x + metres, z))


def test_a_finished_challenge_she_comes_past_is_done_without_a_visit():
    record = _record()
    ui, past = SimpleNamespace(minimap=SimpleNamespace()), _stop(10179).target
    marker.tents_passed(ui, _stop(10145), record, 100000)
    ui.minimap.passing(_image(), _fix())
    frame = _image()
    ui.minimap.passing(frame, _fix())
    # The same picture read twice is one look
    ui.minimap.passing(frame, _fix())
    marker.tents_settle(ui, record)
    assert record.available(past)
    for metres in 0., 0., 2., 2.5:
        # However many pictures, one standing place is one look
        ui.minimap.passing(*_past(metres))
    marker.tents_settle(ui, record)
    assert record.available(past)
    ui.minimap.passing(*_past(4.))
    marker.tents_settle(ui, record)
    assert record.entries[past.key]['status'] == 'done' and not record.available(past)


def test_one_look_without_the_tick_keeps_a_challenge_open():
    record = _record()
    ui = SimpleNamespace(minimap=SimpleNamespace())
    marker.tents_passed(ui, _stop(10145), record, 100000)
    for metres, checked in enumerate((True, True, False, True, True, True, True)):
        ui.minimap.passing(*_past(metres, checked))
    marker.tents_settle(ui, record)
    assert record.available(_stop(10179).target)


def test_the_tent_of_a_lost_round_counts_from_the_way_back_on():
    record, own = _record(), _stop(10179)
    ui = SimpleNamespace(minimap=SimpleNamespace())
    marker.tents_passed(ui, own, record, 100000)
    for _ in range(4):
        # Read by the visit itself, TentObservation
        ui.minimap.passing(_image(), _fix())
    record.failed(own.target, reached=True, tried=True)
    marker.tents_passed(ui, _stop(10145), record, 100000)
    assert record.entries[own.target.key]['status'] != 'done'
    for metres in 0., 2., 4.:
        ui.minimap.passing(*_past(metres))
    marker.tents_passed(ui, _stop(10148), record, 100000)
    assert record.entries[own.target.key]['status'] == 'done'


def test_chests_that_are_left_keep_their_visit():
    record, target = _record(), _stop(10179).target
    record.done(target)
    record.chests_left(target, 1)
    before = {k: v for k, v in record.entries[target.key].items() if k != 'counted'}
    assert record.finished_before(target) is False
    assert before.items() <= record.entries[target.key].items()
