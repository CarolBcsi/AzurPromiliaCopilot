"""Verify the original scenic tent without touching the unrelated light or nearby creatures."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
from module.base.button import get_button
from tasks.explore.minigames import photo_marker as photo
from tasks.explore.minigames.cage_route import _clear_flight, _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.keywords import Teleport
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX, RADAR_SPECS
from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import load_map
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP, World


@pytest.mark.parametrize('pl,centre,height,node', [
    (10148, (-394., 187.), 139.407, 1000016), (10149, (635., -269.), 213.38, 1000004),
])
def test_scenic_observation_preserves_identity_and_has_a_dry_pad(pl, centre, height, node):
    spec = minigame_spec(pl)
    original = spec.to_route_target()
    stage = photo.photo_marker_target(original)
    assert stage.position == centre and stage.height == pytest.approx(height, abs=.02)
    assert replace(stage, position=original.position, height=original.height) == original
    assert stage.key == original.key and photo.photo_marker_target(stage) is stage
    walk = load_walk(spec.plane)
    ui = World.__new__(World)
    ui.nav_walk = lambda _: walk
    ui.nav_gate_at = lambda *a: None
    ui.nav_gates_closed = lambda *a: []
    ui.nav_height_here = lambda p: _floor(walk.mesh, p)
    landing = Teleport.instances[node].landing
    assert _clear_flight(ui, spec.plane, walk.mesh, landing, centre, height)
    ui.minimap = SimpleNamespace(plane=spec.plane, position=landing)
    ui.nav_fly_has_stamina = False
    ui._fly_plane_confirmed_set().add(spec.plane)
    assert ui._should_fly_shortcut(landing, centre, [centre], walk=walk, height=stage.height)
    if pl == 10149:
        # A clear chord alone did not prevent the 59-waypoint walking detour.
        assert ui._nav_target_has_roof(spec.plane, (633., -269.), height=213.325, start=landing)
    for angle in range(0, 360, 15):
        x, z = centre
        edge = x + 3. * math.cos(math.radians(angle)), z + 3. * math.sin(math.radians(angle))
        pixels = math.dist(edge, original.position) * load_map(spec.plane).px_per_m
        assert MIN_RADAR_RADIUS_PX < pixels < RADAR_SPECS['minigame'][2]
    if pl == 10148:
        # At 10:27 the distant light was beside group 5314. The lookout
        # lies on the opposite side of the challenge in a separate valley.
        assert math.dist(centre, (-400.37, 159.41)) > 28.
        assert original.height - stage.height > 32.


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'changed', 'scored', 'shifted', 'water', 'unsafe', 'cliff', 'missing', 'nearby', 'wild',
])
def test_invalid_observation_leaves_the_original_target(monkeypatch, bad):
    spec = minigame_spec(10147 if bad == 'other' else 10148)
    target = spec.to_route_target()
    if bad == 'changed':
        target = replace(target, position=(-399., 172.))
    if bad == 'jp':
        monkeypatch.setattr(photo, 'game_lang', lambda: 'jp')
    if bad == 'scored':
        monkeypatch.setattr(photo, 'minigame_spec', lambda _: replace(spec, scores=(1, 2, 3)))
    if bad == 'shifted':
        monkeypatch.setattr(photo, 'minigame_spec', lambda _: replace(spec, objects=()))
    if bad == 'water':
        monkeypatch.setattr(photo, '_floor', lambda *a: None)
    if bad == 'unsafe':
        monkeypatch.setattr(photo, '_clear_pad', lambda *a: False)
    if bad == 'cliff':
        monkeypatch.setattr(photo, '_level_passage_pad', lambda *a: False)
    if bad == 'missing':
        monkeypatch.setattr(photo, 'load_walk', lambda _: None)
    if bad == 'nearby':
        monkeypatch.setattr(photo, 'minigame_specs', lambda _: [replace(spec, id=10147)])
    if bad == 'wild':
        monkeypatch.setattr(photo, '_hazards', lambda _: [(-393., 186.)])
    assert photo.photo_marker_target(target) is target


def _session(pl, states, bad=None):
    ui = Mock()
    spec = minigame_spec(pl)
    point = (photo.FIRE_LOOKOUTS if spec.type == 9 else photo.PHOTO_LOOKOUTS)[pl]
    ui._has_nav_context.return_value = ui.is_in_main.return_value = True
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = spec.pos[2] if bad == 'level' else _floor(load_walk(spec.plane).mesh, point)
    ui.nav_gate_at.side_effect = lambda plane, p: (
        (bad == 'gate' and p == spec.pos[:2]) or (bad == 'arrival_gate' and p == point))
    ui.appear.return_value = bad == 'popup'
    ui.is_flying.return_value = bad == 'flying'
    ui.is_mounted.return_value = bad == 'mounted'
    ui._mg_is_challenge_hud.return_value = bad == 'hud'
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.field_special_kibo.side_effect = lambda: 'special' if bad == 'special' and ui.index == 2 else None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' and ui.index == 2 else []
    mp = load_map(spec.plane)

    def frames(skip_first, **kw):
        assert not skip_first
        for i, state in enumerate(states, 1):
            ui.index = i
            loc = point
            if i == 2:
                loc = {'drift': (point[0] + .6, point[1]), 'original': spec.pos[:2]}.get(bad, point)
            ui.minimap.update.return_value = MinimapResult(
                position=loc, plane=101000 if bad == 'plane' else spec.plane, local=bad != 'global',
                similarity=.69 if bad == 'weak' else .94, inlier=.73)
            icon, player = mp.world_to_image(*spec.pos[:2]), mp.world_to_image(*loc)
            x, y = [round(a + b + c - d) for a, b, c, d in zip(MINIMAP_CENTER, MINIMAP_CENTER_OFFSET, icon, player)]
            frame = np.full((720, 1280, 3), (82, 124, 98), np.uint8)
            frame[200:280, 400:475] = 100 if bad in ('frozen', 'noise') else 60 * i
            if bad == 'noise' and i == 2:
                frame[128:528:8, 240:1056:8] += 28
            if state is not None:
                template = MG_MARKER_COMPLETE if state else MG_MARKER_PENDING
                frame[y - 10:y + 11, x - 8:x + 9] = get_button(template).templates[0].image
            if bad == 'neighbour':
                frame[y - 10:y + 11, x + 11:x + 28] = get_button(MG_MARKER_PENDING).templates[0].image
            ui.device.image = frame
            yield None

    ui.loop.side_effect = frames
    return ui, spec


@pytest.mark.parametrize('pl', [10148, 10149])
@pytest.mark.parametrize('states,expected', [
    ([True, True], DONE), ([False, False], FAILED), ([True], SKIP), ([True, False], SKIP),
    ([None, None], SKIP), ([True, None, True], SKIP), ([None, True, True], DONE),
])
def test_two_fresh_tents_required_for_both_verdicts(pl, states, expected):
    ui, spec = _session(pl, states)
    assert photo.observe_photo_marker(ui, spec) == expected
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'gate', 'arrival_gate', 'level', 'flying', 'mounted', 'hud', 'popup', 'combat',
    'special', 'wild', 'drift', 'original', 'plane', 'weak', 'global', 'neighbour', 'frozen', 'noise',
])
def test_protected_or_inconclusive_frames_cannot_control_or_claim(monkeypatch, bad):
    ui, spec = _session(10148, [True, True], bad)
    if bad == 'other':
        spec = minigame_spec(10147)
    if bad == 'jp':
        monkeypatch.setattr(photo, 'game_lang', lambda: 'jp')
    assert photo.observe_photo_marker(ui, spec) == SKIP
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui.device.click.assert_not_called()
