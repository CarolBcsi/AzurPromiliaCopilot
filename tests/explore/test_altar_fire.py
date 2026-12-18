"""Use the real PL10174 mesh. Never infer individual toggles from the parent objective."""

import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import altar, altar_fire as fire
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_minigame_altar import _row, _ui


def _session(monkeypatch, bad=None):
    child = child_playable_spec(minigame_spec(10200), 10174)
    bowls = {o.idx: child.object_world_pos(o)[:2] for o in child.objects_by_tag('sz')}
    ui = _ui(child)
    ui.nav_walk = load_walk
    ui.minimap.position = (-568.8, -21.19)
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'gate'
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'global', plane=child.plane, similarity=.93, inlier=.78)

    def frames(**kw):
        for i in range(5):
            ui.device.image[120, 240] = 0 if bad == 'frozen' else i
            yield None

    def move(plane, target, **kw):
        assert plane == child.plane and not kw['allow_fly'] and kw['speed'] == 'walk'
        assert math.dist(target[:2], ui.minimap.position) < 8.
        ui.moves.append(target)
        ui.minimap.position = target[:2]
        return bad != 'blocked'

    left = set()

    def read(_):
        gap, index = min((math.dist(pos, ui.minimap.position), i) for i, pos in bowls.items())
        if gap > 2.2:
            return []
        if index in ui.clicks and bad != 'stays':
            # Live 05:20: the lit bowl offered 调查 again two seconds after the cast.
            if bad != 'returns' or index not in left:
                left.add(index)
                return []
        row = _row('调查')
        row.button = index
        return [row] * (2 if bad == 'rows' else 1)

    ui.loop = frames
    ui._mg_move_to = move
    monkeypatch.setattr(fire, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(fire, '_quiet_entrance', lambda _: bad != 'plate')
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', read)
    return ui, child, bowls


@pytest.mark.parametrize('bad', [None, 'returns'])
def test_10174_six_bowls_from_the_inner_aisle(monkeypatch, bad):
    ui, child, bowls = _session(monkeypatch, bad)
    assert ui.solve_t09_spirit_steps(child) == DONE
    assert ui.clicks == [3, 5, 6, 8, 9, 10]
    for i in ui.clicks:
        nearest = min(ui.moves, key=lambda p: math.dist(p[:2], bowls[i]))
        assert math.dist(nearest[:2], bowls[i]) == pytest.approx(1.55)
        assert (nearest[1] > bowls[i][1]) == (i > 5)
        assert fire._floor(load_walk(child.plane).mesh, nearest[:2]) is not None
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['frozen', 'gate', 'global', 'plate', 'blocked', 'rows', 'stays'])
def test_10174_no_fallback_to_a_neighbour(monkeypatch, bad):
    ui, child, _ = _session(monkeypatch, bad)
    assert ui.solve_t09_spirit_steps(child) == FAILED
    assert ui.clicks == ([3] if bad == 'stays' else [])
    if bad not in ('blocked', 'rows', 'stays'):
        assert not ui.moves


@pytest.mark.parametrize('outside', [(-556.98, -28.81), (-558.31, -28.71), (-558.36, -29.5)])
def test_10174_stalled_outside_bowls_nine_and_ten(monkeypatch, outside):
    ui, child, bowls = _session(monkeypatch)
    ui.minimap.position = outside
    ui.clicks = [3, 5, 6, 8, 9]
    assert math.dist(outside, bowls[9]) < math.dist(outside, bowls[10])
    assert not fire.approach_altar_fire(ui, child, altar.fire_child_plan(child)[-1], outside)
    assert not ui.moves


@pytest.mark.parametrize('active', [(True, False, False, False, True), (False,) * 5])
def test_10174_a_hidden_header_does_not_end_the_aisle_position(monkeypatch, active):
    # 19:24:24 (mg-altar8): the header stayed hidden over the stairs; the settled fix decides the position.
    ui, child, _ = _session(monkeypatch)
    monkeypatch.setattr('tasks.explore.minigames.altar._active', Mock(side_effect=active))
    assert fire._position(ui, child.plane) is not None
    assert not ui.clicks and not ui.moves


@pytest.mark.parametrize('repair', [False, True])
def test_10174_old_challenge_never_replays_a_partial_sequence(monkeypatch, repair):
    spec = minigame_spec(10200)
    ui = _ui(spec)
    ui.nav_walk = load_walk
    ui.solve_t09_spirit_steps = Mock(return_value=DONE)
    monkeypatch.setattr(altar, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(altar, '_count', lambda *a, **kw: 0)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [_row('修复' if repair else '调查')])
    assert ui.solve_t14_altar(spec) == FAILED
    assert ui.clicks == (['修复'] if repair else [])
    ui.solve_t09_spirit_steps.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
