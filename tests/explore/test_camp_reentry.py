"""Silent T12 sites in Harvest Valley must still show a real reward interaction."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX
from tasks.map.resource.resource import load_map
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.mark.parametrize('pl, here', [
    (20066, (355.12, 954.64)), (20314, (64.87, 1128.04)), (10257, (-453.17, 318.01)),
])
def test_surveyed_lookout_is_dry_and_outside_the_player_arrow(pl, here):
    spec = minigame_spec(pl)
    walk = load_walk(spec.plane)
    pad = camps._camp_lookout(walk, spec, here)
    assert pad is not None
    px = load_map(spec.plane).px_per_m
    assert (math.dist(spec.pos[:2], pad[:2]) - 2.5) * px > MIN_RADAR_RADIUS_PX
    assert abs(pad[2] - spec.pos[2]) < 3.
    line = walk.line(here, pad[:2])
    assert not line.is_blocked and not line.water and not line.steep
    assert camps._camp_lookout(None, spec, here) is None


def _session(monkeypatch, states):
    spec = minigame_spec(20314)
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    pad = (52.46, 1141.10, 256.84)
    ui = Mock()
    ui.device.image = None
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.appear.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_combat.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.chest_count = 0
    ui.minimap.position = chest[:2]
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, similarity=.98, inlier=.61)
    ui.interact_until_gone.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.loop.side_effect = lambda **kw: range(len(states))

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.minimap.position = target[:2]
        return True

    ui._mg_move_to.side_effect = move
    monkeypatch.setattr(camps, '_camp_lookout', lambda *args: pad)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [])
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [])
    monkeypatch.setattr('tasks.map.minimap.radar.minimap_check_target_icon', Mock(side_effect=states))
    return ui, spec, chest, pad


@pytest.mark.parametrize('states, returns', [
    ([False, False], False), ([None, True], False), ([True, None, True], False), ([True, True], True),
])
def test_reentry_does_not_count_radar_or_absence_as_a_clear(monkeypatch, states, returns):
    ui, spec, chest, pad = _session(monkeypatch, states)
    result = camps._quiet_reentry(ui, spec, chest[:2], chest)
    assert result == ('reentered' if returns else FAILED)
    assert ui._mg_move_to.call_count == 1 + returns
    assert ui._mg_move_to.call_args_list[0].args[1] == pad
    ui.field_fight.assert_not_called()
    assert not ui.chest_count


@pytest.mark.parametrize('guard', ['rare', 'wild', 'large', 'combat', 'popup', 'marker', 'gate'])
def test_never_probe_while_protected_or_near_another_box(monkeypatch, guard):
    ui, spec, chest, _ = _session(monkeypatch, [True, True])
    if guard == 'rare':
        ui.field_special_kibo.return_value = ('shiny',)
    elif guard == 'wild':
        ui.field_kibo_plates.return_value = [object()]
    elif guard == 'large':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    elif guard == 'combat':
        ui.is_field_combat.return_value = True
    elif guard == 'popup':
        ui.appear.return_value = True
    elif guard == 'marker':
        monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [object()])
    else:
        ui.nav_flight_clear_of_gates.return_value = False
    assert camps._quiet_reentry(ui, spec, chest[:2], chest) in (SKIP, FAILED)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('claimed', [False, True])
def test_still_present_retries_once_and_only_opening_can_complete(monkeypatch, claimed):
    ui, spec, chest, pad = _session(monkeypatch, [True, True])
    ui.interact_until_gone.side_effect = lambda *a, **kw: (
        claimed and ui._mg_move_to.call_count >= 4 and ui.minimap.position == chest[:2])
    assert camps.clear_camp(ui, spec) == (DONE if claimed else FAILED)
    assert sum(c.args[1] == pad for c in ui._mg_move_to.call_args_list) == 1
    ui.field_fight.assert_not_called()
    assert ui.chest_count == int(claimed)


@pytest.mark.parametrize('radar', [True, None])
def test_positive_tick_survives_tent_presence_or_inconclusive_radar(monkeypatch, radar):
    ui, spec, chest, pad = _session(monkeypatch, [radar, radar, radar])
    ticks = Mock(side_effect=[True, True])
    monkeypatch.setattr('tasks.explore.minigames.marker.completed_marker', ticks)
    assert camps._quiet_reentry(ui, spec, chest[:2], chest) == DONE
    assert ticks.call_count == 2 and ui._mg_checked_camp == spec.id
    assert ui._mg_move_to.call_count == 1 and ui._mg_move_to.call_args.args[1] == pad
    assert not ui.chest_count
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_one_tick_on_a_disappearing_tent_cannot_confirm(monkeypatch):
    ui, spec, chest, _ = _session(monkeypatch, [None, None, False, False])
    ticks = Mock(side_effect=[True, None, True, False])
    monkeypatch.setattr('tasks.explore.minigames.marker.completed_marker', ticks)
    assert camps._quiet_reentry(ui, spec, chest[:2], chest) == FAILED
    assert not ui.chest_count


def _offset_session(monkeypatch, states, bad=None):
    import numpy as np

    from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
    from module.base.button import get_button
    from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET

    ui, _, _, _ = _session(monkeypatch, states)
    spec = minigame_spec(10257)
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    guard = camps._guards(spec)[0]
    here = (-453.17, 318.01)  # 06:54:42.765. The old view still had the player arrow covering the tent.
    pad = (-444.655, 336.285, 104.595)
    mp = load_map(spec.plane)
    assert math.dist(here, spec.pos[:2]) * mp.px_per_m < MIN_RADAR_RADIUS_PX
    assert math.dist(here, chest[:2]) < .75 and math.dist(here, guard[:2]) < 1.1
    ui.minimap.position = (-457.38, 325.02)
    ui._mg_is_challenge_hud.return_value = bad == 'active'
    ui.interact_rows.return_value = [object()] if bad == 'row' else []
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, plane=spec.plane,
        local=not (bad == 'global' and ui.minimap.position == spec.pos[:2]),
        similarity=.96, inlier=.72,
    )
    ui.field_special_kibo.side_effect = lambda: (
        'special' if bad == 'special' and ui.minimap.position == pad[:2] else None)
    ui.field_kibo_plates.side_effect = lambda: [object()] if bad == 'wild' and ui.minimap.position == pad[:2] else []

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        if target == spec.pos and bad == 'short':
            return True
        ui.minimap.position = here if target == guard else target[:2]
        return True

    def frames(**kw):
        if ui.minimap.position != pad[:2]:
            yield from range(4)
            return
        xy = mp.world_to_image(*spec.pos[:2])
        player = mp.world_to_image(*pad[:2])
        x, y = [round(a + b + c - d) for a, b, c, d in zip(MINIMAP_CENTER, MINIMAP_CENTER_OFFSET, xy, player)]
        if bad == 'neighbour':
            x += 16
        for state in states:
            ui.device.image = np.full((720, 1280, 3), (82, 124, 98), np.uint8)
            if state is not None:
                face = MG_MARKER_COMPLETE if state else MG_MARKER_PENDING
                ui.device.image[y - 10:y + 11, x - 8:x + 9] = get_button(face).templates[0].image
            yield None

    ui.loop.side_effect = frames
    ui._mg_move_to.side_effect = move
    monkeypatch.setattr(camps, '_camp_lookout', lambda *args: pad)
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators',
                        lambda _: [object()] if bad == 'indicator' and ui.minimap.position == pad[:2] else [])
    monkeypatch.setattr('tasks.map.minimap.radar.minimap_check_target_icon',
                        lambda *a: pytest.fail('A generic tent cannot verify an offset challenge'))
    return ui, spec, pad


@pytest.mark.parametrize('states,expected', [
    ([True, True], DONE), ([None, True, True], DONE), ([True, None, True], FAILED), ([False, False], FAILED),
])
def test_10257_rechecks_the_specific_tent_only_after_both_site_visits(monkeypatch, states, expected):
    ui, spec, pad = _offset_session(monkeypatch, states)
    assert camps.clear_camp(ui, spec) == expected
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == [spec.pos, camps._guards(spec)[0], pad]
    if expected == DONE:
        assert ui._mg_checked_camp == spec.id
    else:
        assert '_mg_checked_camp' not in vars(ui)
    assert not ui.chest_count
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    'short', 'global', 'gate', 'active', 'row', 'special', 'wild', 'indicator', 'neighbour',
])
def test_10257_unconfirmed_marker_or_protected_observation_cannot_count(monkeypatch, bad):
    ui, spec, pad = _offset_session(monkeypatch, [True, True], bad=bad)
    assert camps.clear_camp(ui, spec) in (FAILED, SKIP)
    if bad in ('short', 'global', 'gate', 'active', 'row'):
        assert all(c.args[1] != pad for c in ui._mg_move_to.call_args_list)
    assert not ui.chest_count
    ui.field_fight.assert_not_called()
