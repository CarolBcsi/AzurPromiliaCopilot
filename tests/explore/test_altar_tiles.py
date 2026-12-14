"""The two nine-pad altar children have their own route and no independent reward or reset."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import altar, tiles
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec, solve_t08_tile_walk
from tasks.explore.minigames.solvers_extra import child_playable_spec, parse_t14_child_ids
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED


@pytest.fixture(params=[(10199, 10133, 272.), (12062, 12063, 225.)])
def child_board(request):
    parent_id, child_id, heading = request.param
    parent = minigame_spec(parent_id)
    assert parse_t14_child_ids(parent)[0] == child_id
    child = child_playable_spec(parent, child_id)
    assert child.type == 39 and child.parsed_params()['parentPlayableId'] == str(parent_id)
    assert altar.repair_goals(parent)[0] == altar.OBJECTIVES['altar_organ_04']
    return parent, child, heading


def test_the_entry_and_eight_adjacent_steps_reach_only_the_nine_pads(child_board):
    _, child, heading = child_board
    path = solve_t08_tile_walk(child)
    squares = child.objects_by_spawner(6040720)
    assert [o.idx for o in squares] == list(range(1, 10))
    assert path == [child.object_world_pos(o) for o in squares]
    assert squares[0].tag == 'entry' and all(o.tag == 'common' for o in squares[1:])
    # The effect overlaps pad seven. Neither it nor the totem is a tenth pad.
    effect = child.object_world_pos(child.objects_by_tag('effect')[0])
    assert math.dist(effect[:2], path[6][:2]) <= .011 and effect not in path
    assert len(set(path)) == 9 and not tiles.tile_portals(child)
    stage = tiles.entry_approach(path, child.plane)
    assert abs(angle_diff(bearing(stage, path[0]), heading)) < .5
    assert math.dist(stage[:2], path[0][:2]) == pytest.approx(2.303, abs=.005)
    walk = load_walk(child.plane)
    origin = (192.62, -303.8) if child.id == 10133 else child.pos[:2]
    points = [origin, stage[:2], *(p[:2] for p in path)]
    for i, (start, end) in enumerate(zip(points, points[1:])):
        if i >= 2:
            assert 1.51 <= math.dist(start, end) <= 1.55
        line = walk.line(start, end)
        assert not line.is_blocked and not line.water and not line.steep
        for p in (start, *_samples(start, end, .25)):
            height = _floor(walk.mesh, p)
            assert height is not None and abs(height - child.pos[2]) < .4


@pytest.mark.parametrize('kind', ['individual', 'parent_only', 'jump_to_two', 'regressed'])
def test_child_walk_never_restarts_the_parent_or_claims_a_chest(child_board, monkeypatch, kind):
    parent, child, _ = child_board
    path = solve_t08_tile_walk(child)
    stage = tiles.entry_approach(path, child.plane)
    ui = Mock()
    ui.device.image = None
    ui.is_in_main.return_value = True
    ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.minimap.position = child.pos[:2]
    ui.loop.side_effect = lambda **kw: range(12)
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=child.plane, similarity=.975, inlier=.56, camera=257.)
    visits = []

    def approach(plane, dest, **kw):
        assert plane == child.plane and not kw['allow_fly'] and dest == stage
        ui.minimap.position = stage[:2]
        return True

    def pulse(board, heading, seconds, *, hop=False):
        assert not board.spec.can_restart and board.total == 9 and not hop
        angle = math.radians(heading + 257. + GotoController.CONE_OFFSET)
        x, z = ui.minimap.position
        ui.minimap.position = x + 1.3 * seconds * math.sin(angle), z + 1.3 * seconds * math.cos(angle)
        tile = min(path, key=lambda p: math.dist(ui.minimap.position, p[:2]))
        if math.dist(ui.minimap.position, tile[:2]) <= .65 and (not visits or visits[-1] != tile):
            visits.append(tile)

    def count(board):
        board._hud = True
        if not visits or kind == 'parent_only':
            return None
        if kind == 'jump_to_two':
            return 2, 9
        if kind == 'regressed' and len(visits) >= 3:
            return 1, 9
        return len(visits), 9

    ui._mg_move_to.side_effect = approach
    monkeypatch.setattr(tiles.TileWalk, '_pulse', pulse)
    monkeypatch.setattr(tiles.TileWalk, '_count', count)
    monkeypatch.setattr(tiles.Timer, 'reached', lambda self: True)
    assert altar._child(ui, child, 0, altar.repair_goals(parent)) == (DONE if kind == 'individual' else FAILED)
    assert visits == path[:{'individual': 9, 'parent_only': 1, 'jump_to_two': 1, 'regressed': 3}[kind]]
    ui.appear_then_click.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.interact_until_gone.assert_not_called()
