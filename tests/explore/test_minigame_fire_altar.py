"""T09 祭火之坛. Replay missed prompts, neighbouring bowls and successful chest approaches."""
from types import SimpleNamespace

import pytest

from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from tasks.explore.minigames.data import minigame_spec, minigame_specs, solve_t09_pillar_toggles
from tasks.explore.minigames.runner import OCR_MG_INTERACT, WorldMinigames
from tasks.map.world.world import DONE, FAILED


def _row(text):
    return SimpleNamespace(ocr_text=text, button=text)


def _altar(spec, monkeypatch):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.toggles = [spec.object_world_pos(o) for o in solve_t09_pillar_toggles(spec)]
    ui.chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui.moves = []
    ui.clicked = []
    ui.device = SimpleNamespace(image=None, click=ui.clicked.append)
    ui.is_in_main = lambda: True
    ui.loop = lambda **kw: range(4)
    ui._mg_settle = lambda *_a: None
    ui._mg_dismount = lambda: None
    ui.minimap = SimpleNamespace(position=spec.pos[:2])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=ui.minimap.position, similarity=0.93, inlier=0.65)
    ui.appear = lambda b, **kw: b == MG_SUBMAP_CHALLENGE_CHECK and 0 < len(ui.clicked) < len(ui.toggles)
    ui.interact_until_gone = lambda *a, **k: True
    ui.harvest_nearby_chests = lambda **kw: pytest.fail('a field chest cannot be evidence of an altar clear')

    def move(plane, pos, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.moves.append(pos)
        ui.minimap.position = pos[:2]
        return True

    ui._mg_move_to = move
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [_row('宝箱'), _row('调查')])
    return ui


def test_t09_all_layouts_click_exact_plan_then_fixed_chest(monkeypatch):
    for spec in minigame_specs(types=[9]):
        ui = _altar(spec, monkeypatch)
        assert ui.solve_t09_spirit_steps(spec) == DONE
        assert ui.moves == [*ui.toggles, ui.chest]
        assert ui.clicked == ['调查'] * len(ui.toggles)
        assert ui.chest_count == 1


@pytest.mark.parametrize('pl, index, stop', [
    (20236, 1, (775.50, 221.52)), (20379, 1, (1322.64, 1341.18)), (20379, 3, (1317.78, 1338.66)),
])
def test_t09_timeout_with_valid_interaction_at_solid_centre(monkeypatch, pl, index, stop):
    spec = minigame_spec(pl)
    ui = _altar(spec, monkeypatch)
    move = ui._mg_move_to

    def timeout(*args, **kw):
        move(*args, **kw)
        if len(ui.moves) - 1 == index:
            ui.minimap.position = stop
            return False
        return True

    ui._mg_move_to = timeout
    assert ui.solve_t09_spirit_steps(spec) == DONE
    assert ui.moves == [*ui.toggles, ui.chest]


def test_t09_missing_first_prompt_reapproaches_same_fire(monkeypatch):
    spec = minigame_spec(20239)
    ui = _altar(spec, monkeypatch)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [] if len(ui.moves) == 1 else [_row('调查')])
    assert ui.solve_t09_spirit_steps(spec) == DONE
    assert ui.moves[1] not in ui.toggles
    assert ui.moves[2:] == [*ui.toggles, ui.chest]
    assert ui.clicked == ['调查'] * 3


@pytest.mark.parametrize('labels', [[], ['开启宝箱'], ['调查', '调查'], ['调查并购买'], ['月麻']])
def test_t09_missing_or_ambiguous_prompt_never_clicks_or_scans(monkeypatch, labels):
    spec = minigame_spec(10162)
    ui = _altar(spec, monkeypatch)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [_row(t) for t in labels])
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert not ui.clicked and not ui.chest_count
    assert ui.toggles[1] not in ui.moves and ui.chest not in ui.moves


def test_t09_adjacent_fire_cannot_substitute(monkeypatch):
    spec = minigame_spec(20237)
    ui = _altar(spec, monkeypatch)
    move = ui._mg_move_to

    def blocked(*args, **kw):
        move(*args, **kw)
        if len(ui.moves) >= 3:
            ui.minimap.position = (282.99, 616.49)
            return False
        return True

    ui._mg_move_to = blocked
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert ui.clicked == ['调查', '调查']
    assert ui.chest not in ui.moves


@pytest.mark.parametrize('pl,leg,here,intervening', [
    (10164, 1, (359.09, -326.14), 1),
    (10270, 1, (76.91, 280.63), 3),
    (20237, 2, (281.27, 614.12), 2),
])
def test_t09_replays_walk_around_a_solid_fire_before_selecting_the_next(monkeypatch, pl, leg, here, intervening):
    import math

    from tasks.map.route.walk import load_walk

    spec = minigame_spec(pl)
    ui = _altar(spec, monkeypatch)
    ui.nav_walk = load_walk
    ui.is_field_combat = lambda: False
    ui.nav_flight_clear_of_gates = lambda *a: True
    move = ui._mg_move_to
    detours = []

    def replay(plane, pos, **kw):
        if pos == ui.toggles[leg] and not detours:
            pytest.fail('walked into the wrong fire before looking for a safe flank')
        if pos not in ui.toggles and pos != ui.chest:
            assert kw['speed'] == 'walk' and len(ui.clicked) == leg
            detours.append(pos)
        move(plane, pos, **kw)
        if pos == ui.toggles[leg - 1]:
            ui.minimap.position = here
        return True

    ui._mg_move_to = replay
    assert ui.solve_t09_spirit_steps(spec) == DONE
    assert len(ui.clicked) == len(ui.toggles) and ui.chest_count == 1
    flank, = detours
    other = spec.object_world_pos(spec.objects_by_tag('sz')[intervening])
    assert math.dist(flank[:2], other[:2]) > 1.75
    if pl == 20237:
        # 09:50:12 walking straight stopped 0.89 m from fire 2 instead
        # of fire 3. The opposite side at (285.05, 615.59) is off mesh.
        assert flank[:2] == pytest.approx((281.48, 618.17), abs=.02)
    for start, end in [(here, flank), (flank, ui.toggles[leg])]:
        line = load_walk(spec.plane).line(start[:2], end[:2])
        assert not line.is_blocked and not line.water and not line.steep
        dx, dz = end[0] - start[0], end[1] - start[1]
        assert abs((other[0] - start[0]) * dz - (other[1] - start[1]) * dx) / line.length > 1.25


@pytest.mark.parametrize('bad', ['wall', 'water', 'steep', 'layer', 'no_mesh', 'combat', 'popup', 'reset', 'drift'])
def test_t09_no_unverified_shortcut_past_the_middle_fire(monkeypatch, bad):
    spec = minigame_spec(10270)
    ui = _altar(spec, monkeypatch)
    line = SimpleNamespace(is_blocked=False, water=bad == 'water', steep=bad == 'steep', length=4.)
    mesh = SimpleNamespace(vertex_y=[228.], tags=[0], contains=lambda *a: True, candidates=lambda p: [0],
                           height=lambda *a: 225. if bad == 'layer' else 228.)
    ui.nav_walk = lambda _: SimpleNamespace(line=lambda *a: line, mesh=None if bad == 'no_mesh' else mesh)
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'wall'
    ui.is_field_combat = lambda: bad == 'combat' and len(ui.clicked) == 1
    original = ui.appear

    def appear(button, **kw):
        if button == MG_SUBMAP_CHALLENGE_CHECK and bad == 'reset' and len(ui.moves) == 2:
            return False
        if button != MG_SUBMAP_CHALLENGE_CHECK and bad == 'popup' and len(ui.clicked) == 1:
            return True
        return original(button, **kw)

    ui.appear = appear
    move = ui._mg_move_to

    def replay(*a, **kw):
        move(*a, **kw)
        if bad == 'drift' and len(ui.moves) == 2:
            ui.minimap.position = (77.885, 282.661)
        return True

    ui._mg_move_to = replay
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert ui.clicked == ['调查'] and not ui.chest_count
    assert ui.toggles[1] not in ui.moves


@pytest.mark.parametrize('pl', [10162, 20239])
def test_t09_wide_open_legs_retain_the_original_toggle_order(monkeypatch, pl):
    from tasks.map.route.walk import load_walk

    spec = minigame_spec(pl)
    ui = _altar(spec, monkeypatch)
    ui.nav_walk = load_walk
    assert ui.solve_t09_spirit_steps(spec) == DONE
    assert ui.moves == [*ui.toggles, ui.chest]
    assert ui.clicked == ['调查'] * len(ui.toggles)


@pytest.mark.parametrize('pl,missed', [
    (10162, (629.23, -289.21)), (20237, (278.81, 612.45)), (20239, (652.12, 1161.46)),
])
def test_t09_missing_first_prompt_recovers_only_on_a_measured_dry_flank(monkeypatch, pl, missed):
    import math

    from tasks.map.route.navmesh import WATER_TAG
    from tasks.map.route.walk import load_walk

    spec = minigame_spec(pl)
    ui = _altar(spec, monkeypatch)
    ui.nav_walk = load_walk
    ui.is_field_combat = lambda: False
    ui.nav_flight_clear_of_gates = lambda *a: True
    move = ui._mg_move_to

    def replay(*a, **kw):
        move(*a, **kw)
        if len(ui.moves) == 1:
            ui.minimap.position = missed
        return True

    ui._mg_move_to = replay
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [] if len(ui.moves) == 1 else [_row('调查')])
    assert ui.solve_t09_spirit_steps(spec) == DONE
    flank = ui.moves[1]
    mesh = load_walk(spec.plane).mesh
    tiles = [t for t in mesh.candidates(flank[:2]) if mesh.contains(t, flank[:2])]
    assert tiles and all(mesh.tags[t] != WATER_TAG and abs(mesh.height(t, flank[:2]) - flank[2]) < 1.25 for t in tiles)
    assert all(math.dist(flank[:2], spec.object_world_pos(o)[:2]) > 1.75 for o in spec.objects_by_tag('sz'))
    assert ui.moves[0] == ui.moves[2] == ui.toggles[0]
    assert ui.clicked == ['调查'] * len(ui.toggles)


def test_t09_unstable_investigate_row_never_taps(monkeypatch):
    spec = minigame_spec(10162)
    ui = _altar(spec, monkeypatch)
    reads = iter([[_row('调查')], []] * 4)
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: next(reads))
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert not ui.clicked


def test_t09_walking_to_next_fire_after_reset_never_starts_mid_plan(monkeypatch):
    spec = minigame_spec(20239)
    ui = _altar(spec, monkeypatch)
    ui.appear = lambda *a, **k: len(ui.moves) == 1
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert ui.clicked == ['调查']


def test_t09_cannot_claim_chest_from_a_different_position(monkeypatch):
    spec = minigame_spec(20379)
    ui = _altar(spec, monkeypatch)
    move = ui._mg_move_to
    ui._mg_move_to = lambda plane, pos, **kw: pos != ui.chest and move(plane, pos, **kw)
    ui.interact_until_gone = lambda *a, **kw: pytest.fail('field chest row at last fire')
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert not ui.chest_count


@pytest.mark.parametrize('missing', ['active', 'finished', 'reward', 'position'])
def test_t09_requires_active_to_finished_transition_and_chest(monkeypatch, missing):
    spec = minigame_spec(10152)
    ui = _altar(spec, monkeypatch)
    if missing == 'active':
        ui.appear = lambda *a, **k: False
    elif missing == 'finished':
        ui.appear = lambda *a, **k: True
    elif missing == 'position':
        ui.minimap.update = lambda *a, **k: SimpleNamespace(position=None, similarity=0., inlier=0.)
    else:
        ui.interact_until_gone = lambda *a, **k: False
    assert ui.solve_t09_spirit_steps(spec) == FAILED
    assert not ui.chest_count
    if missing != 'reward':
        assert ui.chest not in ui.moves
