"""Quiet PL20316, with two real but disconnected shelf triangles on the Fris mesh."""
import math
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.chest import indicator
from tasks.explore.minigames import camp_perch as perch
from tasks.explore.minigames import camp_catch
from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.keywords import WorldInteraction_23
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED


@pytest.fixture(autouse=True)
def guards_out_of_view(monkeypatch):
    """These camps are passive kibo camps (camp_roster.KIBO). The defeat path found no guard tag in view and did not
    reach the chest, so the ordinary approach goes on (camp_catch.catch_camp_guards returns None)."""
    monkeypatch.setattr(camp_catch, 'catch_camp_guards', lambda *args: None)
    from tasks.explore.minigames import camp_defeat

    monkeypatch.setattr(camp_defeat, 'defeat_camp_guards', lambda *args: None)


def _session(monkeypatch, bad=None):
    spec = minigame_spec(20316)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.minimap = SimpleNamespace(plane=spec.plane, position=perch.ORIGIN)
    ui.nav_walk = lambda plane=None: load_walk(plane or spec.plane)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = bad == 'glider'
    ui._nav_fly_plane_confirmed = {spec.plane}
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui._mg_settle = ui._mg_dismount = ui._mg_face_nearby = lambda *a: None
    ui.is_in_main = lambda: True
    ui.is_combo = ui.is_auto_fighting = ui._mg_is_challenge_hud = lambda: False
    ui.is_field_combat = lambda: bad == 'combat'
    ui.is_mounted = lambda: ui.air or bad == 'mount'
    ui.is_flying = lambda: ui.air
    ui.appear = lambda a, **kw: bad == 'popup' and a == perch.POPUP_CONFIRM
    ui.air = ui.landed = False
    ui.field_special_kibo = lambda: 'special' if bad == 'special' and ui.landed else None
    ui.field_kibo_plates = lambda: [object()] if bad == 'plate' or (bad == 'air_plate' and ui.air) else []
    ui.field_fight = Mock()
    ui.interact_until_gone = Mock(return_value=bad != 'stays')
    ui.camera_set = Mock(return_value=bad != 'turn')
    ui.chest_count = 0
    monkeypatch.setattr(camps, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(perch, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(camps, '_observe', lambda *args: ('quiet', None))
    monkeypatch.setattr(perch, 'walk_pulse', Mock())
    if bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *args: False
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    elif bad == 'pad':
        monkeypatch.setattr(perch, '_clear_pad', lambda *a: False)
    elif bad == 'upper_gap':
        base = perch._floor
        monkeypatch.setattr(perch, '_floor', lambda m, p: None if p[0] > 129.6 else base(m, p))

    def markers(_):
        x = 880 if bad == 'shift' else 554
        mark = indicator.ChestIndicator((x, 298), 3 if bad == 'distance' else 2, 'left' if bad == 'side' else '')
        return [mark] * (2 if bad == 'two' else 0 if bad == 'absent' else 1)

    monkeypatch.setattr(indicator, 'chest_indicators', markers)
    monkeypatch.setattr(perch, 'chest_indicators', markers)

    def rows(_):
        if not ui.landed:
            return []
        row = SimpleNamespace(matched_keyword=WorldInteraction_23, ocr_text='开启' if bad == 'text' else '开启宝箱',
                              center=(809, 408 if bad == 'offset' else 364))
        return [row] * (2 if bad == 'duplicate' else 0 if bad == 'empty' else 1)

    def frames(**kw):
        for i in range(2):
            ui.device.image[120:264, 240:450] = 50 if bad == 'frozen' else i * 75
            yield None

    def fix(*a, **k):
        camera = 56.3 if ui.minimap.position == perch.ORIGIN else 0.
        return SimpleNamespace(position=ui.minimap.position, local=bad != 'global', camera=camera,
                               rotation=180. if bad == 'backwards' else 0., plane=spec.plane,
                               similarity=.975, inlier=.35 if bad == 'weak' else .62)

    def walk(plane, target, **kw):
        if target == spec.pos:
            # The original return to the chest stuck against the wall.
            return False
        assert target[:2] == perch.LAUNCH and not kw['allow_fly'] and kw['speed'] == 'walk'
        if bad != 'walk':
            ui.minimap.position = target[:2]
        return True

    def takeoff(climb_s, heading):
        assert 1.5 < climb_s < 1.6 and abs(heading) < 1.
        ui.minimap.position = (129.1, 342.2 if bad == 'drift' else 350.)
        ui.air = True
        return True

    def land(**kw):
        ui.minimap.position = perch.LAUNCH if bad == 'lower' else perch.PERCH
        ui.air, ui.landed = False, True

    ui.loop = frames
    ui.minimap.update = fix
    ui.interact_rows = rows
    ui._mg_move_to = Mock(side_effect=walk)
    ui.fly_takeoff = Mock(side_effect=takeoff)
    ui.fly_land = Mock(side_effect=land)
    return ui, spec


@pytest.mark.parametrize('bad', [
    'jp', 'glider', 'plate', 'mount', 'combat', 'popup', 'turn', 'weak', 'global', 'gate', 'roof', 'pad',
    'upper_gap', 'walk', 'shift', 'side', 'two', 'distance', 'absent', 'frozen', 'backwards',
])
def test_20316_needs_a_single_verified_shelf_and_a_dry_launch(monkeypatch, bad):
    ui, spec = _session(monkeypatch, bad)
    assert perch.claim_perch(ui, spec, perch.ORIGIN, spec.pos, time.monotonic() + 120.) == FAILED
    ui.fly_takeoff.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'lower', 'air_plate', 'drift', 'special', 'text', 'offset', 'duplicate', 'empty', 'stays',
])
def test_20316_clear_camp_needs_two_exact_prompts_on_the_upper_floor(monkeypatch, bad):
    ui, spec = _session(monkeypatch, bad)
    if bad is None:
        mesh = ui.nav_walk().mesh
        assert mesh.route(perch.ORIGIN, spec.pos[:2], heights=(230.64, spec.pos[2]), radius=1.4).status == 'no_route'
        assert math.dist(perch.ORIGIN, spec.pos[:2]) == pytest.approx(1.85, abs=.01)
    assert camps.clear_camp(ui, spec) == (DONE if bad is None else FAILED)
    assert ui.chest_count == int(bad is None)
    assert ui.interact_until_gone.call_count == int(bad in (None, 'stays'))
    assert ui.fly_takeoff.call_count == 1
    ui.fly_land.assert_called_once_with(dismount=True, quick=True, drop_height=2.4)
    ui.field_fight.assert_not_called()
    if bad in ('air_plate', 'drift'):
        perch.walk_pulse.assert_not_called()


def test_20316_sealed_chest_does_not_authorise_a_flight(monkeypatch):
    from tests.explore.test_camp_chest_facing import _links

    ui, spec = _session(monkeypatch)
    _links(ui.device.image, 13)
    assert camps.clear_camp(ui, spec) == FAILED
    assert not ui.landed and not ui.chest_count
    ui.interact_until_gone.assert_not_called()


def test_20316_no_chest_keeps_the_existing_marker_check(monkeypatch):
    ui, spec = _session(monkeypatch, 'absent')
    lookup = Mock(return_value=FAILED)
    monkeypatch.setattr(camps, '_quiet_reentry', lookup)
    assert camps.clear_camp(ui, spec) == FAILED
    lookup.assert_called_once_with(ui, spec, perch.ORIGIN, spec.pos)
    ui.fly_takeoff.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    assert not ui.chest_count
