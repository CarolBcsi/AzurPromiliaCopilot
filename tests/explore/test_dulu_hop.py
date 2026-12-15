"""A circle step held by a low fence: jump once, then give up instead of bouncing until the timer ends."""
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
    # First step from the rear, a short one along the rope, the jump, then stop
    assert [hop for *_, hop in ui.steps] == [False, True]
    assert len(ui.steps) == 2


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
