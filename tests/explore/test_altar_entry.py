"""Approach the side where 开启 was visible without triggering the altar."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import altar, altar_entry as entry
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_altar import _ui


def _session(spec):
    ui = _ui(spec)
    ui.nav_walk = load_walk
    ui.nav_fly_has_stamina = False
    ui.appear = lambda *a, **k: False
    ui.nav_gate_at = lambda *a: False
    ui.collectible_flight_enabled = lambda *_: True
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui._nav_target_has_roof = lambda *a, **k: False
    return ui


@pytest.mark.parametrize('bad', [
    None, 'lang', 'other', 'stamina', 'locked', 'roof', 'door', 'mesh', 'pad', 'blocked',
])
def test_stair_landing_does_not_change_the_original_key(monkeypatch, bad):
    spec = minigame_spec(12062 if bad != 'other' else 10200)
    original = spec.to_route_target()
    ui = _session(spec)
    if bad == 'lang':
        monkeypatch.setattr(entry, 'game_lang', lambda: 'jp')
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'locked':
        ui.collectible_flight_enabled = lambda *_: False
    if bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    if bad == 'door':
        ui.nav_gate_at = lambda *a: True
    if bad == 'mesh':
        ui.nav_walk = lambda *_: None
    if bad == 'pad':
        monkeypatch.setattr(entry, '_clear_pad', lambda *args: False)
    if bad == 'blocked':
        ui.nav_flight_clear_of_gates = lambda *a: False
    result = entry.stair_target(ui, original)
    if bad:
        assert result is original
    else:
        assert result.key == original.key and result.ref == original.ref
        assert result.position == entry._STAIRS and result.height == pytest.approx(120.25, abs=.05)
    assert not ui.clicks


@pytest.mark.parametrize('pid,position', [(10200, (-529.79, -26.18)), (12062, entry._STAIRS)])
@pytest.mark.parametrize('bad', [
    None, 'active', 'unsafe', 'late', 'global', 'weak', 'other_plane', 'one', 'gate', 'stuck', 'drift', 'overrun',
])
def test_walk_only_from_the_safe_side_and_recheck_the_last_position(monkeypatch, pid, position, bad):
    spec = minigame_spec(pid)
    ui = _session(spec)
    ui.minimap.position = position
    pillar = spec.object_world_pos(spec.objects_by_tag('main')[0])
    target = entry._ENTRIES[pid][1]
    monkeypatch.setattr(altar, '_quiet_entrance', lambda _: bad != 'unsafe' and not (bad == 'late' and ui.moves))
    monkeypatch.setattr(altar, '_active', lambda _: bad == 'active')
    ui.loop = lambda **kwargs: range(1 if bad == 'one' else 2)

    def fix(*a, **k):
        p = ui.minimap.position
        if bad == 'drift' and not ui.moves:
            p = (position[0] + 1.25, position[1])
        if bad == 'overrun' and ui.moves:
            p = pillar[:2]
        return SimpleNamespace(position=p, plane=101000 if bad == 'other_plane' else 100000,
                               local=bad != 'global', similarity=.77 if bad == 'weak' else .94, inlier=.65)

    ui.minimap.update = fix
    if bad == 'gate':
        ui.nav_gate_at = lambda _, p: p == target
    if bad == 'stuck':
        ui._mg_move_to = Mock(return_value=False)
    assert entry.approach_main(ui, spec, pillar) is (None if bad == 'active' else bad is None)
    if bad in (None, 'late', 'overrun'):
        assert len(ui.moves) == 1 and ui.moves[0][:2] == target
    else:
        assert not ui.moves
    assert not ui.clicks
