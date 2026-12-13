"""PL10314: require an independent range and ground check for a return across the cliff."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.chest import indicator
from tasks.explore.minigames import cage_route, camps
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.keywords import WorldInteraction_23, WorldInteraction_24
from tasks.map.resource.resource import bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED

ORIGIN = (-210.69, 388.29)


@pytest.fixture
def ledge(monkeypatch):
    spec = minigame_spec(10314)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = lambda plane=None: load_walk(plane or spec.plane)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {spec.plane}
    ui.minimap = SimpleNamespace(plane=spec.plane, position=ORIGIN)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        plane=ui.minimap.plane, position=ui.minimap.position, local=True, camera=237.1, similarity=.97, inlier=.74)
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.is_in_main = lambda: True
    ui.appear = ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda *a: False
    ui.is_mounted = ui.is_flying = ui._mg_is_challenge_hud = lambda: False
    ui.field_special_kibo = ui._mg_dismount = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.field_fight = Mock(return_value='win')
    ui.camera_set = Mock(return_value=True)
    ui.interact_until_gone = Mock(return_value=True)
    ui.row = SimpleNamespace(ocr_text='开启宝箱', matched_keyword=WorldInteraction_23, center=(809, 364))
    ui.interact_rows = lambda _: [ui.row] if ui._mg_move_to.called else []
    ui.markers = [indicator.ChestIndicator((640, 275), 27)]
    ui.frozen = False
    monkeypatch.setattr(indicator, 'chest_indicators', lambda _: ui.markers)
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')

    def frames(**kw):
        for i in range(2):
            ui.device.image[120:296, 240:420] = 15 if ui.frozen else 15 + i * 50
            yield

    def fly(wp, end):
        assert wp.position == spec.pos[:2] and wp.height == pytest.approx(169.12, abs=.02)
        assert wp.precise and end and ui.nav_height == pytest.approx(160.85, abs=.02)
        assert not wp.expected_end[0]()
        ui.minimap.position = wp.position
        ui.nav_height_set(wp.height, wp.position)
        return ['arrive']

    def walk(plane, point, **kw):
        assert plane == spec.plane and point == reward and not kw['allow_fly'] and kw['speed'] == 'walk'
        ui.minimap.position = (-231., 374.5)
        return True

    ui.loop = frames
    ui._goto_fly = Mock(side_effect=fly)
    ui._mg_move_to = Mock(side_effect=walk)
    return ui, spec, reward


def test_10314_off_mesh_exit_and_independent_upper_landing(ledge):
    ui, spec, reward = ledge
    walk = ui.nav_walk()
    mesh = walk.mesh
    assert cage_route._floor(mesh, ORIGIN) is None
    assert mesh.route(ORIGIN, reward[:2], heights=(None, reward[2]), radius=1.4).status == 'no_route'
    (dist, t), = mesh._bucket_candidates(ORIGIN, 2.)
    y = float(mesh.height(t, mesh._nearest_point(t, ORIGIN)))
    assert dist == pytest.approx(1.57, abs=.02) and y == pytest.approx(160.85, abs=.02)
    assert math.dist((*ORIGIN, y), reward) == pytest.approx(26.85, abs=.02)
    assert ui.nav_flight_profile(spec.plane, ORIGIN, reward[:2], reward[2])[0] == pytest.approx(145., abs=.1)
    assert cage_route._clear_pad(walk, spec.pos[:2], 169.12)
    assert camps._dry_camp_step(ui, spec, walk, (spec.pos[:2], 169.12), reward)


@pytest.mark.parametrize('bad', [
    'jp', 'different_site', 'short_budget', 'glider', 'ground', 'no_launch', 'unconfirmed', 'wrong_plane',
    'unsafe_pad', 'weak', 'roof', 'drift', 'mounted', 'flying', 'combat', 'wild', 'special', 'popup', 'turn',
    'no_marker', 'two_markers', 'clamped', 'occluded', 'wrong_angle', 'wrong_range', 'frozen', 'gate',
])
def test_10314_refuse_unverified_returns_without_trying_a_ground_detour(ledge, monkeypatch, bad):
    ui, spec, reward = ledge
    if bad == 'jp':
        monkeypatch.setattr(camps, 'game_lang', lambda: 'jp')
    elif bad == 'different_site':
        spec = minigame_spec(20294)
    elif bad == 'glider':
        ui.nav_fly_has_stamina = True
    elif bad == 'ground':
        ui.map_mount = False
    elif bad == 'no_launch':
        ui.nav_fly_allowed = lambda _: False
    elif bad == 'unconfirmed':
        ui._nav_fly_plane_confirmed.clear()
    elif bad == 'wrong_plane':
        ui.minimap.plane = 101000
    elif bad == 'unsafe_pad':
        monkeypatch.setattr(cage_route, '_clear_pad', lambda *a: False)
    elif bad == 'weak':
        ui.minimap.update = lambda *a, **k: SimpleNamespace(plane=spec.plane, local=False)
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    elif bad == 'drift':
        ui.minimap.position = (-209., 387.)
    elif bad == 'mounted':
        ui.is_mounted = lambda: True
    elif bad == 'flying':
        ui.is_flying = lambda: True
    elif bad == 'combat':
        ui.is_combo = lambda: True
    elif bad == 'wild':
        ui.field_kibo_plates = lambda: [object()]
    elif bad == 'special':
        ui.field_special_kibo = lambda: 'shiny'
    elif bad == 'popup':
        ui.appear = lambda a: a == camps.POPUP_CONFIRM
    elif bad == 'turn':
        ui.camera_set.return_value = False
    elif bad == 'no_marker':
        ui.markers.clear()
    elif bad == 'two_markers':
        ui.markers *= 2
    elif bad == 'clamped':
        ui.markers[0].side = 'right'
    elif bad == 'occluded':
        ui.markers[0].distance = 0
    elif bad == 'wrong_angle':
        ui.markers[0].point = (1000, 275)
    elif bad == 'wrong_range':
        ui.markers[0].distance = 35
    elif bad == 'frozen':
        ui.frozen = True
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    deadline = 0. if bad == 'short_budget' else float('inf')
    assert camps._ledge_return(ui, spec, reward, deadline) == FAILED
    ui._goto_fly.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('bad', [
    'lost', 'no_arrival', 'late_protection', 'false_walk', 'wrong_row', 'two_rows', 'no_row', 'still_open',
    'late_combat', 'late_special', 'stale_view', None,
])
def test_10314_verified_win_only_unlocks_one_return_and_one_checked_chest(ledge, monkeypatch, bad):
    ui, spec, reward = ledge
    states = iter([('combat', None), ('quiet', None)])
    monkeypatch.setattr(camps, '_observe', lambda *a: next(states))
    if bad == 'lost':
        ui._goto_fly.side_effect = lambda *a, **k: ['lost']
    elif bad == 'no_arrival':
        ui._goto_fly.side_effect = lambda *a, **k: ['arrive']
    elif bad == 'late_protection':
        ui.field_kibo_plates = lambda: [object()] if ui.minimap.position == spec.pos[:2] else []
    elif bad == 'false_walk':
        ui._mg_move_to.side_effect = lambda *a, **k: True
    elif bad == 'wrong_row':
        ui.row.matched_keyword = WorldInteraction_24
    elif bad == 'two_rows':
        ui.interact_rows = lambda _: [ui.row, ui.row] if ui._mg_move_to.called else []
    elif bad == 'no_row':
        ui.interact_rows = lambda _: []
    elif bad == 'still_open':
        ui.interact_until_gone.return_value = False
    elif bad == 'late_combat':
        ui.is_field_combat = lambda: ui._mg_move_to.called
    elif bad == 'late_special':
        ui.field_special_kibo = lambda: 'special' if ui._mg_move_to.called else None
    elif bad == 'stale_view':
        walk = ui._mg_move_to.side_effect

        def stale(*a, **k):
            ui.frozen = True
            return walk(*a, **k)

        ui._mg_move_to.side_effect = stale
    assert camps.clear_camp(ui, spec) == (DONE if bad is None else FAILED)
    ui.field_fight.assert_called_once()
    assert not ui.field_fight.call_args.kwargs['provoke']
    ui.camera_set.assert_called_once_with(bearing(ORIGIN, reward), threshold=12, trials=4)
    ui._goto_fly.assert_called_once()
    assert ui._mg_move_to.call_count == int(bad not in ('lost', 'no_arrival', 'late_protection'))
    assert ui.interact_until_gone.call_count == int(bad in ('still_open', None))
    assert ui.chest_count == int(bad is None)
