"""A circle step held by a low fence: jump once, then give up instead of bouncing until the timer ends."""
import math
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import dulu
from tasks.explore.minigames.data import minigame_spec

SPEC = minigame_spec(20002)
SPAWN = (389.097, 425.86, 206.311)
PEN = (393.887, 407.66, 206.135)
# 14:58:33-45, positions read before each circle step against the rope fence
STUCK = [(385.75, 435.66), (386.53, 437.41), (387.31, 436.44), (386.76, 436.62), (387.32, 436.42)]
ANIMAL = (392.0, 430.0)


class Budget:
    def reached(self):
        return False


@pytest.fixture
def ui(monkeypatch):
    ui = SimpleNamespace(minimap=SimpleNamespace(position=None), map_camera=0., steps=[])
    positions = iter(STUCK)

    def reacquire(*a, **kw):
        ui.minimap.position = next(positions)
        return ANIMAL

    def step(ui_, here, dest, **kw):
        ui.steps.append((here, dest, kw.get('hop', False)))

    monkeypatch.setattr(dulu, '_reacquire', reacquire)
    monkeypatch.setattr(dulu, '_step', step)
    monkeypatch.setattr(dulu, 'game_lang', lambda: 'en')
    return ui


def test_blocked_rear_jumps_once_then_stops(ui):
    props = [SPEC.object_world_pos(o)[:2] for o in SPEC.objects_by_spawner(6040750, 6021850)]
    assert not dulu.drive_dulu(ui, SPAWN, PEN, budget=Budget(), delivered=lambda: False, props=props)
    # First step from the rear, the jump, then once round the other side (12-19 20004), its own jump, then stop
    assert [hop for *_, hop in ui.steps] == [False, True, False, True]
    first, other = ui.steps[0][1], ui.steps[2][1]
    a, b = (dulu.bearing(ANIMAL, p) - dulu.bearing(ANIMAL, here) for here, p in (ui.steps[0][:2], ui.steps[2][:2]))
    assert ((a + 180) % 360 - 180) * ((b + 180) % 360 - 180) < 0, (first, other)


def test_progressing_circle_never_jumps(monkeypatch, ui):
    track = iter([(385.75, 435.66), (390.5, 439.3), (391.6, 435.5)])
    monkeypatch.setattr(dulu, '_reacquire', lambda *a, **kw: setattr(ui.minimap, 'position', next(track)) or ANIMAL)
    dulu.drive_dulu(ui, SPAWN, PEN, budget=Budget(), delivered=lambda: len(ui.steps) >= 3, props=[])
    assert not any(hop for *_, hop in ui.steps)


def test_blocked_drive_jumps_once(monkeypatch, ui):
    # 20112 14:49:53-14:50:04 (wave 11): the drive slid sideways along a ledge, gaining under 1 m
    track = iter([(390.5, 439.3), (390.5, 439.3), (390.6, 439.2), (390.6, 439.25)])
    monkeypatch.setattr(dulu, '_reacquire',
                        lambda *a, **kw: setattr(ui.minimap, 'position', next(track)) or (391.8, 434.))
    dulu.drive_dulu(ui, SPAWN, PEN, budget=Budget(), delivered=lambda: False, props=[])
    assert [hop for *_, hop in ui.steps][:2] == [False, True]


def test_a_jump_that_worked_does_not_end_the_round_on_a_later_weak_step(monkeypatch, ui):
    # Live 12-19 06:35:05-22 20003: the jump cleared the fence, three steps brought the Dulu from 20.8
    # to 17 m, then one weak drive ended the round as if the rear were walled. Jump again instead.
    ui.minimap.position = (385.75, 435.66)
    script = iter(['weak', 'ok', 'ok', 'weak', 'ok', 'ok'])

    def step(ui_, here, dest, **kw):
        ui.steps.append((here, dest, kw.get('hop', False)))
        if next(script, 'ok') == 'ok':
            ui.minimap.position = dest

    monkeypatch.setattr(dulu, '_step', step)
    monkeypatch.setattr(dulu, '_reacquire', lambda *a, **kw: ANIMAL)
    assert dulu.drive_dulu(ui, SPAWN, PEN, budget=Budget(), delivered=lambda: len(ui.steps) >= 6, props=[])
    assert [hop for *_, hop in ui.steps] == [False, True, False, False, True, False]


def test_a_fourth_jump_means_the_rear_is_walled(monkeypatch, ui):
    ui.minimap.position = (385.75, 435.66)
    script = iter(['weak', 'ok'] * 6)

    def step(ui_, here, dest, **kw):
        ui.steps.append((here, dest, kw.get('hop', False)))
        if next(script, 'ok') == 'ok':
            ui.minimap.position = dest

    monkeypatch.setattr(dulu, '_step', step)
    monkeypatch.setattr(dulu, '_reacquire', lambda *a, **kw: ANIMAL)
    assert not dulu.drive_dulu(ui, SPAWN, PEN, budget=Budget(), delivered=lambda: False, props=[])
    assert sum(hop for *_, hop in ui.steps) == 3


def test_a_vanished_marker_near_the_pen_gets_two_pushes_towards_it(monkeypatch, ui):
    # 12-19 15:02:44-52 20003: the third Dulu, 11 m from the pen and 5 m ahead, left the screen for good
    near = (PEN[0] + 2., PEN[1] + 10.)
    ui.minimap.position = (near[0] + 1., near[1] + 6.)
    seen = iter([near])

    def reacquire(*a, **kw):
        # The search saw no marker at all
        ui._dulu_marker_seen = False
        return next(seen, None)

    monkeypatch.setattr(dulu, '_reacquire', reacquire)

    def step(ui_, here, dest, **kw):
        ui.steps.append((here, dest, kw.get('hop', False)))
        ui.minimap.position = dest

    monkeypatch.setattr(dulu, '_step', step)
    assert not dulu.drive_dulu(ui, SPAWN, PEN, budget=Budget(), delivered=lambda: False, props=[])
    # The sighted push and two blind ones, each closer to the pen
    assert len(ui.steps) == 3
    gaps = [math.dist(dest, PEN[:2]) for _, dest, _ in ui.steps]
    assert gaps[2] < gaps[0]
