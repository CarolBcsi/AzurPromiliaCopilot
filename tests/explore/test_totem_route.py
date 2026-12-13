"""PL10222 has a lower valley directly under the ledge."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import runner, totem_entry
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk


@pytest.fixture
def ledge(monkeypatch):
    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui.nav_walk = lambda plane=100000: load_walk(plane)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {100000}
    ui.minimap = SimpleNamespace(plane=100000)
    monkeypatch.setattr(totem_entry, 'game_lang', lambda: 'cn')
    return ui, minigame_spec(10222).to_route_target()


def test_10222_both_measured_overshoots_fit_on_the_inset_deck(ledge):
    ui, target = ledge
    spec = minigame_spec(10222)
    base = spec.object_world_pos(spec.objects_by_tag('base')[0])
    mesh = ui.nav_walk().mesh
    pad = totem_entry.totem_route_target(ui, target)
    assert pad.position == pytest.approx((647.989, -257.218))
    assert pad.height == pytest.approx(255.76, abs=.02)
    assert replace(pad, position=target.position, height=target.height) == target
    assert pad.key == target.key and totem_entry.totem_route_target(ui, pad) is pad
    for x, z in [(648.74, -261.43), (648.74, -261.65)]:
        assert totem_entry._upper_floor(mesh, (x, z), base[2]) is None
        assert totem_entry._upper_floor(mesh, (x, z), 213.4) == pytest.approx(213.4, abs=.1)
        replay = x, z + pad.position[1] - target.position[1]
        assert totem_entry._upper_floor(mesh, replay, base[2]) == pytest.approx(pad.height, abs=.03)
    ui.nav_height_here = lambda _: 213.4
    assert not totem_entry._pedestal_floor(ui, spec, pad.position, base)
    ui.nav_height_here = lambda _: pad.height
    assert totem_entry._pedestal_floor(ui, spec, pad.position, base)


@pytest.mark.parametrize('bad', [
    'other', 'shifted', 'jp', 'glider', 'unknown', 'disabled', 'gate', 'wall', 'no_mesh',
    'water', 'steep', 'roof', 'missing', 'lower', 'bad_return',
])
def test_10222_do_not_replace_unverified_route(ledge, monkeypatch, bad):
    ui, target = ledge
    if bad == 'other':
        target = minigame_spec(10223).to_route_target()
    elif bad == 'shifted':
        target = replace(target, position=(648., -259.))
    elif bad == 'jp':
        monkeypatch.setattr(totem_entry, 'game_lang', lambda: 'jp')
    elif bad in ('glider', 'unknown'):
        ui.nav_fly_has_stamina = True if bad == 'glider' else None
    elif bad == 'disabled':
        ui._collect_aerial_pass = False
    elif bad == 'gate':
        ui.nav_gate_at = lambda _, p: p != target.position
    elif bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != target.position
    elif bad == 'no_mesh':
        ui.nav_walk = lambda *a: None
    elif bad in ('water', 'steep'):
        line = SimpleNamespace(water=bad == 'water', steep=bad == 'steep', is_blocked=False)
        monkeypatch.setattr(ui.nav_walk(), 'line', lambda *a: line)
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **kw: True
    elif bad in ('missing', 'lower'):
        upper = totem_entry._upper_floor

        def partial(mesh, point, height):
            if (bad == 'missing' and point[1] > -256.1) or (bad == 'lower' and point[1] < -259.56):
                return None
            return upper(mesh, point, height)

        monkeypatch.setattr(totem_entry, '_upper_floor', partial)
    elif bad == 'bad_return':
        monkeypatch.setattr(ui.nav_walk().mesh, 'route', lambda *a, **k: SimpleNamespace(status='no_route'))
    assert totem_entry.totem_route_target(ui, target) is target
